"""The grants file: the sign-in's clients and grants, as hashes only.

    STATE/connector/grants/grants.json     the directory 0700, the file 0600

    {"version": 1,
     "clients": {"<client id>": {"registered": t, "held": false, "secret": "<sha256>" | null,
                                 "metadata": {... the registered `KEPT_FIELDS`}}},
     "grants":  {"<8 hex>": {"client": id, "label": str | null, "resource": "O/mcp",
                             "kind": "sign-in" | "key", "app": str | null,
                             "identity": str | null,
                             "made": t, "used": t | null, "refreshed": t,
                             "access": "<sha256>", "access_expires": t,
                             "refresh": "<sha256>", "retired": ["<sha256>", ...],
                             "previous": "<sha256>" | null, "rotated": t | null,
                             "replacement_used": bool,
                             "revoked": t | null, "revoked_by": str | null}}}

No token, code or client secret rests here in clear: each is kept as its SHA-256, so a copy
of the file grants nothing. The file is written as one line of JSON, without indentation.

**What a client keeps.** Of what an app registered, a client keeps only `KEPT_FIELDS`, the
fields the connector or the MCP library reads again (`kept`), within these caps (`misfit`):
each text at most `TEXT_MAX_CHARS` characters, at most `CALLBACKS_MAX` callbacks and
`TYPES_MAX` grant or response types, and the kept fields at most `RECORD_MAX_BYTES` as
the file writes them. At every write, a client that never held a grant keeps only
`KEPT_FIELDS`, and one whose fields don't fit the caps is dropped (`_trim_unfinished`). A
client that has held a grant is written as it is, whatever its record holds, so its
grants keep working. A file of either form reads the same to every connector: the
fields and their meaning don't change.

**Kinds.** A grant is a sign-in (`kind` "sign-in", or absent) or a key (`kind` "key"). A
grant without `kind`, `app` or `identity` reads as a sign-in through no known list that
names no identity: every grant made before those fields existed. `app` is the callback
list that admitted the sign-in (`moxi_connector.callbacks.APPS`), written once, at the
grant; a key has none. `identity` is the name the grant acts as, or null.

**Where the token hashes rest.** A sign-in that names no identity keeps them at the top
level, as above. Every key, and every grant that names an identity, keeps them under
`tokens` instead (`access`, `access_expires`, `refresh`, `retired`, `previous`, `rotated`,
`replacement_used`) and none at the top level, so a connector that reads only the top
level answers its tokens as unknown. `refreshed` stays at the top level for every grant.
A key's `tokens` holds only `access`: it has no refresh token and no expiry of its own.
`client` is the text "key" for a key, which no registered client's id (a UUID) can be.

**Refresh.** A refresh rotates the pair, except for a grant whose `app` is "gemini": that
grant keeps one refresh token for its life, and only its access token and its expiry
change. An `app` that is absent, unreadable or any other name rotates.

**No writer undoes another's change.** Every write goes through `Store.change`: it takes
the file's lock, reads the file again under it, changes only the fields its caller owns,
trims the clients that never held a grant (above), and writes the whole file atomically
(`moxi.files.update`). The writers and their fields:

- the connector's process: new clients, the drop of clients that never held a grant past
  `UNFINISHED_KEEP`, new grants and the client's `held` mark, new keys (minted through
  the control socket), rotations and retired hashes, last use (and a key's `refreshed`
  with it), the drop of a grant past its lifetime, the revoke of a grant on
  refresh reuse, and the revoke of every grant at a stop with the switch off;
- `moxi connector revoke <id>`: that grant's revoked mark;
- `moxi connector revoke --all`: every grant's revoked mark, and the removal of every
  client;
- `moxi connector disable`: every grant's revoked mark.

A reader (`Store.view`) keeps the file's parsed form and reads it again whenever its
mtime, size or inode changes, so a revoke from the command line takes effect on the next
call whether the process was up or down when it ran.

A grant is **live** while it is not revoked and less than its lifetime has passed since
its last refresh. It is **stale** while it is live and its resource is not the current
`O/mcp`: an address change, answered 401 until the address comes back.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger("moxi.connector.grants")

MODULE = "connector"
#: The store's directory under the module's state directory, and the file in it.
GRANTS_DIR = "grants"
GRANTS_FILE = "grants.json"
VERSION = 1
#: At most this many clients that never held a grant exist at once.
UNFINISHED_MAX = 64
#: Seconds a client that never held a grant is kept after it registered.
UNFINISHED_KEEP = 24 * 3600
#: Seconds an access token lives.
ACCESS_LIFE = 3600
#: Seconds after a rotation within which the retired refresh token is still answered, while
#: the pair that replaced it has never been used.
GRACE = 600
#: Retired refresh-token hashes a grant keeps (about 83 days at one rotation an hour).
RETIRED_KEEP = 2000
#: Seconds in a day, for `refresh_days`.
DAY = 86400
#: A grant's kinds.
SIGN_IN = "sign-in"
KEY = "key"
#: The `client` a key carries in place of a registered client's id.
KEY_CLIENT = "key"
#: The one `app` whose grants keep one refresh token for their life.
NON_ROTATING_APP = "gemini"
#: The registered fields a client keeps: the ones the connector or the MCP library reads
#: again. Every other field an app sends is dropped before the file sees it.
KEPT_FIELDS = ("client_name", "client_secret_expires_at", "grant_types", "redirect_uris",
               "response_types", "scope", "token_endpoint_auth_method")
#: Characters of each text a client keeps, at most: its name, each callback, its scope,
#: its sign-in method, each grant and response type.
TEXT_MAX_CHARS = 2048
#: Callbacks a client keeps, at most.
CALLBACKS_MAX = 8
#: Grant types, and response types, a client keeps, at most, each.
TYPES_MAX = 8
#: Bytes of a client's kept fields, as the file writes them, at most.
RECORD_MAX_BYTES = 8192
_TEXTS = ("client_name", "scope", "token_endpoint_auth_method")
_LISTS = {"grant_types": TYPES_MAX, "redirect_uris": CALLBACKS_MAX,
          "response_types": TYPES_MAX}


def digest(secret: str) -> str:
    """The SHA-256 of a token, code or secret, in hex: the only form the file keeps."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def same(a: str | None, b: str | None) -> bool:
    """Two hashes compared in constant time; None never matches."""
    return a is not None and b is not None and hmac.compare_digest(a, b)


def new_token() -> str:
    """A fresh access token, refresh token or OAuth code: 256 bits."""
    return secrets.token_urlsafe(32)


def grants_path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/connector/grants/grants.json`."""
    from moxi.paths import Layout

    return Layout(MODULE).state_dir(env) / GRANTS_DIR / GRANTS_FILE


def empty() -> dict[str, Any]:
    return {"version": VERSION, "clients": {}, "grants": {}}


def parse(raw: bytes | None) -> dict[str, Any]:
    """The file's bytes as its mapping; None (no file) is empty. Raises `ValueError` for a
    file that isn't the grants file, so no writer overwrites one it can't read."""
    if raw is None or not raw.strip():
        return empty()
    data = json.loads(raw)
    if (not isinstance(data, dict) or not isinstance(data.get("clients"), dict)
            or not isinstance(data.get("grants"), dict)):
        raise ValueError("the grants file doesn't hold clients and grants")
    return data


def dump(data: Mapping[str, Any]) -> bytes:
    """The file's bytes: one line of JSON, keys sorted, no indentation."""
    return (_compact(data) + "\n").encode("utf-8")


def _compact(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def kept(metadata: Mapping[str, Any]) -> dict[str, Any]:
    """The `KEPT_FIELDS` of what a client registered, those it set."""
    return {k: metadata[k] for k in KEPT_FIELDS if metadata.get(k) is not None}


def misfit(metadata: Mapping[str, Any]) -> str | None:
    """Why a client's kept fields can't be kept, or None when they fit the caps: the
    field that is not the right type or holds too much, or "record" when together they
    are larger than `RECORD_MAX_BYTES`."""
    for name in _TEXTS:
        value = metadata.get(name)
        if value is not None and not _text_fits(value):
            return name
    for name, most in _LISTS.items():
        value = metadata.get(name)
        if value is not None and not (isinstance(value, list) and len(value) <= most
                                      and all(_text_fits(v) for v in value)):
            return name
    expires = metadata.get("client_secret_expires_at")
    if expires is not None and (isinstance(expires, bool) or not isinstance(expires, int)):
        return "client_secret_expires_at"
    if len(_compact(metadata).encode("utf-8")) > RECORD_MAX_BYTES:
        return "record"
    return None


def _text_fits(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= TEXT_MAX_CHARS


def _trim_unfinished(data: dict[str, Any]) -> list[str]:
    """Keep only `KEPT_FIELDS` of every client that never held a grant, and drop each one
    whose fields don't fit the caps. Returns the ids dropped. A client that has held a
    grant is left as it is."""
    gone = []
    for cid, client in list(data["clients"].items()):
        if not isinstance(client, dict):
            continue
        if client.get("held"):
            continue
        metadata = client.get("metadata")
        trimmed = kept(metadata) if isinstance(metadata, dict) else None
        if trimmed is None or misfit(trimmed) is not None:
            del data["clients"][cid]
            gone.append(cid)
        elif trimmed != metadata:
            client["metadata"] = trimmed
    return gone


class Full(Exception):
    """Registration refused: `UNFINISHED_MAX` clients that never held a grant exist."""


class Gone(Exception):
    """The client a grant would be made for is no longer in the file."""


@dataclass(frozen=True)
class Verdict:
    """What a presented refresh token is to its grant: `live` (the grant's current one),
    `grace` (the one just retired, inside its grace), `reuse` (retired, outside it),
    `expired` (the grant's lifetime is over), `revoked`, or `unknown`. `rotated` says
    whether a refresh acted on replaced the refresh token."""

    kind: str
    grant: str | None = None
    rotated: bool = False


def tokens(grant: Mapping[str, Any]) -> Mapping[str, Any]:
    """Where a grant keeps its token hashes: its `tokens` mapping when it has one, else
    the grant itself."""
    found = grant.get("tokens")
    return found if isinstance(found, dict) else grant


def _tokens_rw(grant: dict[str, Any]) -> dict[str, Any]:
    found = grant.get("tokens")
    return found if isinstance(found, dict) else grant


def kind_of(grant: Mapping[str, Any]) -> str:
    """A grant's kind: "key", or "sign-in" for every other value and for none."""
    return KEY if grant.get("kind") == KEY else SIGN_IN


def identity_of(grant: Mapping[str, Any]) -> str | None:
    """The identity a grant acts as, or None."""
    found = grant.get("identity")
    return found if isinstance(found, str) and found else None


def is_bound(grant: Mapping[str, Any]) -> bool:
    """Whether a grant is a key or names an identity: served only by providers that
    declare what they do with a grant's identity."""
    return kind_of(grant) == KEY or identity_of(grant) is not None


def rotates(grant: Mapping[str, Any]) -> bool:
    """Whether a refresh of this grant rotates its refresh token: every grant but one
    whose recorded `app` is "gemini"."""
    return grant.get("app") != NON_ROTATING_APP


def identities(data: Mapping[str, Any], now: float, days: int) -> frozenset[str | None]:
    """The identity of every live grant, stale or not; None for grants that name none."""
    return frozenset(identity_of(g) for g in data["grants"].values()
                     if is_live(g, now, days))


def is_live(grant: Mapping[str, Any], now: float, days: int) -> bool:
    return not grant.get("revoked") and now < grant["refreshed"] + days * DAY


def is_stale(grant: Mapping[str, Any], resource: str | None) -> bool:
    """Whether a grant's resource differs from the current `O/mcp`. With no origin nothing
    is served, so nothing reads as stale."""
    return resource is not None and grant.get("resource") != resource


class Store:
    """The grants file, for the process and the command line alike.

    `clock` gives seconds since the epoch; `days` is `refresh_days`."""

    def __init__(self, path: str | os.PathLike | None = None, *, days: int = 30,
                 clock: Callable[[], float] = time.time):
        self.path = Path(path) if path is not None else grants_path()
        self.days = days
        self.clock = clock
        self._lock = threading.Lock()
        self._data = empty()
        self._stamp: tuple[int, int, int] | None = None
        self._access: dict[str, str] = {}
        self._refresh: dict[str, str] = {}
        self._retired: dict[str, str] = {}

    # -- reading ---------------------------------------------------------------------------

    def exists(self) -> bool:
        return self.path.exists()

    def view(self) -> dict[str, Any]:
        """The file as it is now, read again when it changed since the last read. A file
        that can't be read reads as empty, logged: every token is then refused."""
        try:
            st = os.stat(self.path)
            stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        except FileNotFoundError:
            stamp = (0, 0, 0)
        with self._lock:
            if stamp == self._stamp:
                return self._data
            try:
                data = parse(self.path.read_bytes()) if stamp != (0, 0, 0) else empty()
            except FileNotFoundError:
                data = empty()
            except (OSError, ValueError) as exc:
                log.error("the grants file can't be read, so every token is refused: %s", exc)
                data = empty()
            self._index(data)
            self._data, self._stamp = data, stamp
            return data

    def _index(self, data: Mapping[str, Any]) -> None:
        self._access, self._refresh, self._retired = {}, {}, {}
        for gid, grant in data["grants"].items():
            held = tokens(grant)
            if held.get("access"):
                self._access[held["access"]] = gid
            if held.get("refresh"):
                self._refresh[held["refresh"]] = gid
            for h in held.get("retired") or ():
                self._retired[h] = gid

    def client(self, client_id: str) -> dict[str, Any] | None:
        found = self.view()["clients"].get(client_id)
        return copy.deepcopy(found) if found is not None else None

    def grant(self, gid: str) -> dict[str, Any] | None:
        found = self.view()["grants"].get(gid)
        return copy.deepcopy(found) if found is not None else None

    def by_access(self, token_hash: str) -> tuple[str, dict[str, Any]] | None:
        data = self.view()
        with self._lock:
            gid = self._access.get(token_hash)
        if gid is None or gid not in data["grants"]:
            return None
        grant = data["grants"][gid]
        return (gid, grant) if same(tokens(grant).get("access"), token_hash) else None

    def judge(self, token_hash: str, client_id: str, now: float | None = None) -> Verdict:
        """What a presented refresh token is, read only (`Verdict`)."""
        return _judge(self.view(), token_hash, client_id,
                      self.clock() if now is None else now, self.days, self._find(token_hash))

    def _find(self, token_hash: str) -> str | None:
        self.view()
        with self._lock:
            return self._refresh.get(token_hash) or self._retired.get(token_hash)

    # -- writing ---------------------------------------------------------------------------

    def change(self, fn: Callable[[dict[str, Any]], Any]) -> Any:
        """Run `fn` on the file as it is under its lock, write what it leaves, and return
        what `fn` returned. The next `view` reads the file again."""
        from moxi import files

        out: list[Any] = []

        def apply(raw: bytes | None) -> bytes:
            data = parse(raw)
            out.append(fn(data))
            _trim_unfinished(data)
            return dump(data)

        files.private_dir(self.path.parent)
        files.update(self.path, apply)
        with self._lock:
            self._stamp = None
        return out[0]

    def add_client(self, client_id: str, metadata: Mapping[str, Any],
                   secret_hash: str | None) -> None:
        """Keep a newly registered client, `kept(metadata)`; raise `Full` when
        `UNFINISHED_MAX` clients that never held a grant exist. Drops those past
        `UNFINISHED_KEEP`, and those whose fields don't fit the caps, first. The caller
        checks `misfit` before: a client that doesn't fit is dropped at this write."""
        now = self.clock()

        def fn(data):
            _drop_unfinished(data, now)
            _trim_unfinished(data)
            unfinished = sum(1 for c in data["clients"].values() if not c.get("held"))
            if unfinished >= UNFINISHED_MAX:
                raise Full()
            data["clients"][client_id] = {"registered": now, "held": False,
                                          "secret": secret_hash, "metadata": kept(metadata)}

        self.change(fn)

    def tidy(self) -> dict[str, list[str]]:
        """Drop the clients that never held a grant past `UNFINISHED_KEEP`, and the grants
        past their lifetime. Returns what went, by kind. Writes only when something goes."""
        now = self.clock()
        data = self.view()
        if not (any(_unfinished_old(c, now) for c in data["clients"].values())
                or any(_expired(g, now, self.days) for g in data["grants"].values())):
            return {"clients": [], "grants": []}

        def fn(data):
            return {"clients": _drop_unfinished(data, now),
                    "grants": _drop_expired(data, now, self.days)}

        return self.change(fn)

    def add_grant(self, client_id: str, *, label: str | None, resource: str,
                  access_hash: str, refresh_hash: str, app: str | None = None,
                  identity: str | None = None) -> str:
        """Make a sign-in grant for `client_id` through callback list `app`, acting as
        `identity`, and mark the client as having held one. Returns the grant's 8-hex id.
        Raises `Gone` when the client was dropped meanwhile."""
        now = self.clock()

        def fn(data):
            client = data["clients"].get(client_id)
            if client is None:
                raise Gone(client_id)
            client["held"] = True
            gid = _new_id(data)
            held = {"access": access_hash, "access_expires": now + ACCESS_LIFE,
                    "refresh": refresh_hash, "retired": [], "previous": None,
                    "rotated": None, "replacement_used": False}
            grant = {"client": client_id, "label": label, "resource": resource,
                     "kind": SIGN_IN, "app": app, "identity": identity, "made": now,
                     "used": None, "refreshed": now, "revoked": None, "revoked_by": None}
            if identity is not None:
                grant["tokens"] = held
            else:
                grant.update(held)
            data["grants"][gid] = grant
            return gid

        return self.change(fn)

    def add_key(self, *, label: str | None, identity: str, resource: str,
                access_hash: str) -> str:
        """Make a key acting as `identity`, its hash under `tokens`. Returns its 8-hex id."""
        now = self.clock()

        def fn(data):
            gid = _new_id(data)
            data["grants"][gid] = {
                "client": KEY_CLIENT, "label": label, "resource": resource, "kind": KEY,
                "app": None, "identity": identity, "made": now, "used": None,
                "refreshed": now, "tokens": {"access": access_hash}, "revoked": None,
                "revoked_by": None}
            return gid

        return self.change(fn)

    def refresh(self, token_hash: str, client_id: str, *, access_hash: str | None = None,
                refresh_hash: str | None = None) -> Verdict:
        """Act on a presented refresh token under the lock, judged again there:

        - `live` or `grace`, with a new pair given: rotate. The presented token is retired;
          in its grace the unused replacement is retired too, and no further grace is left.
          A grant that doesn't rotate (`rotates`) takes only the new access token: its
          refresh token stays, and nothing is retired;
        - `reuse`: revoke the whole grant;
        - `expired`: drop the grant;
        - anything else: nothing.

        Without a new pair, `live` and `grace` change nothing. Returns the verdict acted
        on, its `rotated` true when the refresh token was replaced."""
        now = self.clock()

        def fn(data):
            gid = _locate(data, token_hash)
            verdict = _judge(data, token_hash, client_id, now, self.days, gid)
            grant = data["grants"].get(gid) if gid else None
            if verdict.kind == "reuse" and grant is not None:
                grant["revoked"], grant["revoked_by"] = now, "refresh-reuse"
            elif verdict.kind == "expired" and grant is not None:
                del data["grants"][gid]
            elif (verdict.kind in ("live", "grace") and grant is not None
                  and access_hash is not None and refresh_hash is not None):
                held = _tokens_rw(grant)
                held["access"] = access_hash
                held["access_expires"] = now + ACCESS_LIFE
                grant["refreshed"] = now
                if not rotates(grant):
                    return verdict
                retired = list(held.get("retired") or ())
                retired.append(held["refresh"])
                held["previous"] = held["refresh"] if verdict.kind == "live" else None
                held["retired"] = retired[-RETIRED_KEEP:]
                held["refresh"] = refresh_hash
                held["rotated"] = now
                held["replacement_used"] = False
                return Verdict(verdict.kind, verdict.grant, rotated=True)
            return verdict

        return self.change(fn)

    def note_used(self, gid: str, at: float | None = None, *, pair: bool = True) -> None:
        """Write a grant's last use and, unless `pair` is False, that its current pair has
        been used. A writer that doesn't know which pair was used passes False: a use
        before a rotation says nothing about the pair the rotation made."""
        now = self.clock() if at is None else at

        def fn(data):
            grant = data["grants"].get(gid)
            if grant is not None:
                grant["used"] = max(now, grant.get("used") or 0)
                if kind_of(grant) == KEY:
                    grant["refreshed"] = max(now, grant.get("refreshed") or 0)
                elif pair:
                    _tokens_rw(grant)["replacement_used"] = True

        self.change(fn)

    def revoke(self, gid: str, *, by: str) -> bool:
        """Mark one grant revoked. False when there is no such grant."""
        now = self.clock()

        def fn(data):
            grant = data["grants"].get(gid)
            if grant is None:
                return False
            if not grant.get("revoked"):
                grant["revoked"], grant["revoked_by"] = now, by
            return True

        return self.change(fn)

    def revoke_all(self, *, by: str, drop_clients: bool = False) -> int:
        """Mark every grant revoked, and with `drop_clients` remove every client. Returns
        how many live grants were revoked. Writes nothing when there is no file."""
        if not self.exists():
            return 0
        now = self.clock()

        def fn(data):
            count = 0
            for grant in data["grants"].values():
                if not grant.get("revoked"):
                    if is_live(grant, now, self.days):
                        count += 1
                    grant["revoked"], grant["revoked_by"] = now, by
            if drop_clients:
                data["clients"] = {}
            return count

        return self.change(fn)


def _new_id(data: Mapping[str, Any]) -> str:
    gid = secrets.token_hex(4)
    while gid in data["grants"]:
        gid = secrets.token_hex(4)
    return gid


def _locate(data: Mapping[str, Any], token_hash: str) -> str | None:
    for gid, grant in data["grants"].items():
        held = tokens(grant)
        if same(held.get("refresh"), token_hash) or token_hash in (held.get("retired") or ()):
            return gid
    return None


def _judge(data: Mapping[str, Any], token_hash: str, client_id: str, now: float, days: int,
           gid: str | None) -> Verdict:
    grant = data["grants"].get(gid) if gid else None
    if grant is None or grant.get("client") != client_id:
        return Verdict("unknown")
    if grant.get("revoked"):
        return Verdict("revoked", gid)
    if now >= grant["refreshed"] + days * DAY:
        return Verdict("expired", gid)
    held = tokens(grant)
    if same(held.get("refresh"), token_hash):
        return Verdict("live", gid)
    if not rotates(grant):
        return Verdict("unknown")
    if token_hash in (held.get("retired") or ()):
        if (same(held.get("previous"), token_hash) and not held.get("replacement_used")
                and held.get("rotated") is not None and now - held["rotated"] < GRACE):
            return Verdict("grace", gid)
        return Verdict("reuse", gid)
    return Verdict("unknown")


def _unfinished_old(client: Mapping[str, Any], now: float) -> bool:
    return not client.get("held") and now - client.get("registered", 0) >= UNFINISHED_KEEP


def _drop_unfinished(data: dict[str, Any], now: float) -> list[str]:
    gone = [cid for cid, c in data["clients"].items() if _unfinished_old(c, now)]
    for cid in gone:
        del data["clients"][cid]
    return gone


def _expired(grant: Mapping[str, Any], now: float, days: int) -> bool:
    return now >= grant["refreshed"] + days * DAY


def _drop_expired(data: dict[str, Any], now: float, days: int) -> list[str]:
    gone = [gid for gid, g in data["grants"].items() if _expired(g, now, days)]
    for gid in gone:
        del data["grants"][gid]
    return gone


def listing(data: Mapping[str, Any], *, resource: str | None, now: float,
            days: int) -> list[dict[str, Any]]:
    """One row per grant the file keeps, for `moxi connector grants`, `status` and the
    page: its id, label, client name, kind (`sign-in` or `key`), app, identity, when made
    and last used, its state (`live`, `revoked`, `expired`), whether it is stale, and when
    it was revoked and by what (`revoked`, `revoked_by`, null while not revoked). Newest
    first."""
    rows = []
    for gid, grant in data["grants"].items():
        client = data["clients"].get(grant.get("client")) or {}
        name = (client.get("metadata") or {}).get("client_name")
        if grant.get("revoked"):
            state = "revoked"
        elif not is_live(grant, now, days):
            state = "expired"
        else:
            state = "live"
        rows.append({"id": gid, "label": grant.get("label"),
                     "client_name": _shown(name), "client": grant.get("client"),
                     "kind": kind_of(grant), "app": _shown(grant.get("app")),
                     "identity": identity_of(grant),
                     "made": grant.get("made"), "used": grant.get("used"), "state": state,
                     "stale": state == "live" and is_stale(grant, resource),
                     "revoked": grant.get("revoked") or None,
                     "revoked_by": grant.get("revoked_by") if grant.get("revoked") else None})
    rows.sort(key=lambda r: r["made"] or 0, reverse=True)
    return rows


def _shown(name: Any, limit: int = 64) -> str | None:
    """A name a client gave itself, as text: control and format characters removed, cut
    to `limit` characters."""
    if not isinstance(name, str):
        return None
    import unicodedata

    kept = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    return kept[:limit]


__all__ = ["ACCESS_LIFE", "CALLBACKS_MAX", "DAY", "Full", "GRACE", "GRANTS_DIR",
           "GRANTS_FILE", "Gone", "KEPT_FIELDS", "KEY", "KEY_CLIENT", "NON_ROTATING_APP",
           "RECORD_MAX_BYTES", "RETIRED_KEEP", "SIGN_IN", "Store", "TEXT_MAX_CHARS",
           "TYPES_MAX", "UNFINISHED_KEEP", "UNFINISHED_MAX", "Verdict", "digest",
           "grants_path", "identities", "identity_of", "is_bound", "is_live", "is_stale",
           "kept", "kind_of", "listing", "misfit", "new_token", "parse", "rotates", "same",
           "tokens"]
