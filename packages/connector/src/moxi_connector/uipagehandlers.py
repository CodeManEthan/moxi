"""The handlers of the connector's page: reads of local state, and no network call.

Every answer carries `state` (`up` or `error`), `detail` (null when up) and `today`. A read
that fails answers `error` with a fixed line, never an exception's text, which may hold a
path; the class and its traceback are logged once per class and route.

**Two files are read strictly.** The grants file: `grants.parse` over its bytes, a
missing file as the empty one, an `OSError` or `ValueError` (or a grant `grants.listing`
can't read) as unreadable, `GRANTS_UNREADABLE`. `grants.Store.view` isn't used: it logs
that case and gives an empty file, which would show as nobody signed in. tunnel's record
has three answers (`tunnel_read`): an entry, `NONE` and `UNREADABLE`.

`/api/signins` is `grants.listing`'s rows with the grant's `revoked` and `revoked_by`, cut
in two: `live`, and `ended` (revoked or past its lifetime). `stale` is listing's, under the
address set now, and null when that address can't be read. `facilitate` is the switch
file's, read by `facilitate.Switches.is_on` with the grant's entry, and false while
`tools.withheld` withholds `facilitate`. No row carries the client id, a hash or a token.

Like `uipage`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from moxi import modules, times

from . import facilitate, grants
from . import origin as origins
from . import settings as connector_settings
from .uipage import ERROR, SIGNIN_KEYS, UP

log = logging.getLogger("moxi.connector.page")

#: The detail of a read that needs the grants file when it can't be read.
GRANTS_UNREADABLE = "The sign-ins file can't be read."
#: The detail of a read whose settings can't be read.
SETTINGS_UNREADABLE = ("The connector's settings can't be read; moxi config connector check "
                       "says why.")
#: The detail of a read that failed in a way it has no line for.
FAILED = "The connector's page server couldn't read this ({}); its log has the details."

#: tunnel's three answers but an entry: the record holds none for the target, or it
#: can't be read (a tunnel that is installed and doesn't load included).
NONE = "none"
UNREADABLE = "unreadable"

_logged: set[tuple[str, type]] = set()
_logged_lock = threading.Lock()


def _log_once(route: str, exc: BaseException) -> None:
    key = (route, type(exc))
    with _logged_lock:
        first = key not in _logged
        _logged.add(key)
    if first:
        log.error("%s failed (%s)", route, type(exc).__name__, exc_info=exc)


def _today() -> str:
    """The page server's date in the shown zone, `YYYY-MM-DD`."""
    return times.day(time.time())


def _answer(detail: str | None = None, **parts: Any) -> dict[str, Any]:
    return {"state": UP if detail is None else ERROR, "detail": detail, "today": _today(),
            **parts}


# -- the strict reads ------------------------------------------------------------------------

class Unreadable(Exception):
    """A file a read needs can't be read."""


def read_grants() -> dict[str, Any]:
    """The grants file as `grants.parse` gives it, a missing file as the empty one. Raises
    `Unreadable` for any other failure."""
    path = grants.grants_path()
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return grants.empty()
    except OSError as exc:
        raise Unreadable(GRANTS_UNREADABLE) from exc
    try:
        return grants.parse(raw)
    except ValueError as exc:
        raise Unreadable(GRANTS_UNREADABLE) from exc


def read_settings() -> Any:
    """The connector's settings now. Raises `Unreadable` when they can't be read."""
    try:
        return connector_settings.load()
    except Exception as exc:  # noqa: BLE001 - any failure of the config file is this one line
        raise Unreadable(SETTINGS_UNREADABLE) from exc


def tunnel_read() -> Any:
    """tunnel's address of `connector/mcp`: the `Address`, `NONE` while tunnel holds no
    entry or isn't installed, or `UNREADABLE` for any raise and for a tunnel that is
    installed and doesn't load."""
    found = modules.load("tunnel", interface=1)
    if found.state == modules.ABSENT:
        return NONE
    if found.state != modules.PRESENT or found.api is None:
        return UNREADABLE
    try:
        got = found.api.address(*origins.TARGET)
    except Exception:  # noqa: BLE001 - every raise is a record that can't be read
        return UNREADABLE
    return NONE if got is None else got


def set_origin(values: Any, tunnel: Any) -> tuple[bool, origins.Origin | None]:
    """The address set now, as the server would read it: `(known, origin)`. `known` is
    False when it depends on a tunnel record that can't be read."""
    public_url = str(values["public_url"])
    if public_url.strip():
        return True, origins.read(public_url, tunnel=lambda: None)
    if tunnel == UNREADABLE:
        return False, None
    return True, origins.from_address(None if tunnel == NONE else tunnel)


def listed(data: dict[str, Any], *, resource: str | None, days: int) -> list[dict[str, Any]]:
    """`grants.listing`'s rows with each grant's `revoked` and `revoked_by`. Raises
    `Unreadable` for a grant it can't read."""
    try:
        return grants.listing(data, resource=resource, now=time.time(), days=days)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise Unreadable(GRANTS_UNREADABLE) from exc


# -- /api/signins ------------------------------------------------------------------------

def _facilitate_on(*, withheld: bool) -> Callable[[dict[str, Any]], bool]:
    if withheld:
        return lambda row: False
    switches = facilitate.Switches()
    return lambda row: switches.is_on(row["id"], entry=facilitate.entry_of(row))


#: A row's times, each sent only as a number.
_TIMES = ("made", "used", "revoked")
#: A row's texts, each sent only as text.
_TEXTS = ("label", "app", "client_name", "identity", "revoked_by")


def _number(value: Any) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _signin_row(row: dict[str, Any], *, known: bool, on: Callable[[dict], bool]) -> dict:
    out = {key: row.get(key) for key in SIGNIN_KEYS}
    for key in _TIMES:
        out[key] = _number(out[key])
    for key in _TEXTS:
        out[key] = out[key] if isinstance(out[key], str) else None
    out["stale"] = row["stale"] if known else None
    out["facilitate"] = bool(on(row))
    return out


def signins(call: Any) -> dict[str, Any]:
    """`GET /api/signins`: `{live, ended}`, each a list of sign-ins and keys, newest first."""
    try:
        values = read_settings()
        data = read_grants()
        known, found = set_origin(values, tunnel_read())
        rows = listed(data, resource=found.resource if found else None,
                      days=int(values["refresh_days"]))
        withheld = facilitate.TOOL_NAME in (values["tools.withheld"] or ())
        on = _facilitate_on(withheld=withheld)
        out = [_signin_row(row, known=known, on=on) for row in rows]
    except Unreadable as exc:
        return _answer(str(exc), live=[], ended=[])
    except Exception as exc:  # noqa: BLE001 - the page answers, whatever failed
        _log_once("/api/signins", exc)
        return _answer(FAILED.format(type(exc).__name__), live=[], ended=[])
    return _answer(live=[r for r in out if r["state"] == "live"],
                   ended=[r for r in out if r["state"] != "live"])


__all__ = ["FAILED", "GRANTS_UNREADABLE", "NONE", "SETTINGS_UNREADABLE", "UNREADABLE",
           "Unreadable", "listed", "read_grants", "read_settings", "set_origin", "signins",
           "tunnel_read"]
