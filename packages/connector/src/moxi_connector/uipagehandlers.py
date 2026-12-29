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

`/api/door` first asks ui's check (`elsewhere`) over `places`; a line means every other
fact would be about another Moxi home, so the answer is that line alone. Otherwise it reads
the settings (`error` when it can't), tunnel's record, the strict grants read, and the
control socket whatever the switch says (`ask_server`: `answers`, `nobody` when nothing
listens, `unknown` after `checks.ASK_WAIT` seconds or on any other error). It doesn't call
`doctor.take`, which reads two days of the call log and asks no socket with the switch
off, and it opens no day file. Its faults, in this order, are the ones that need no call
log (`FAULTS`): `still-on`, `no-answer`, `unknown`, `tunnel-record`, `no-address`,
`other-address`, `forwards`, `port`, `provider`, `no-tools`, `no-gate`, `row`, `stale`,
`grants` and `reuse`. With the switch off only `still-on`, `unknown`, `tunnel-record` and
`forwards` can show. A fault is `{kind, one, two, fix}`: what, why, and the command that
ends it, null where `two` says what to do by hand. A command that holds a label comes from
`moxi.terminal.pasted_line`, so it runs as it is in this system's shell.

Like `uipage`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from moxi import modules, times

from . import checks, doctor, facilitate, grants
from . import origin as origins
from . import settings as connector_settings
from .uipage import DOOR_KEYS, ERROR, SIGNIN_KEYS, UP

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


# -- /api/door ---------------------------------------------------------------------------

#: The control socket's three answers.
ANSWERS = "answers"
NOBODY = "nobody"
UNKNOWN = "unknown"
#: tunnel's answer that is an address, as `/api/door` names it.
ENTRY = "entry"

#: The fixes the faults give.
ENABLE = "moxi connector enable"
REINSTALL = "moxi install connector"
TUNNEL_DOCTOR = "moxi doctor tunnel"
TUNNEL_ADD = f"moxi tunnel add {doctor.TARGET}"
TUNNEL_REMOVE = f"moxi tunnel remove {doctor.TARGET}"
TUNNEL_REPAIR = "moxi tunnel repair"
RESTART = "moxi services restart connector/server"
#: Where a person sets the address by hand, where no command can.
BY_HAND = "Set its address in Settings › connector."
#: The detail of a Door whose settings can't be read.
DOOR_SETTINGS = ("The connector's settings can't be read, so Moxi can't tell whether the door "
                 "is open; moxi config connector check says why.")


def _ask_status() -> Any:
    """The control socket's `status`, asked whatever the switch says."""
    return checks.ask("status", wait=checks.ASK_WAIT)


def ask_server(ask: Callable[[], Any] | None = None) -> tuple[str, dict[str, Any] | None]:
    """`(server, answer)`: `ANSWERS` with its `status`, `NOBODY` when nothing listens on the
    control socket, or `UNKNOWN` after `checks.ASK_WAIT` seconds without an answer or on
    any other error."""
    from moxi import ipc

    try:
        got = (ask or _ask_status)()
    except ipc.NotServing:
        return NOBODY, None
    except Exception:  # noqa: BLE001 - a timeout or any other failure is not knowing
        return UNKNOWN, None
    return (ANSWERS, got) if isinstance(got, dict) else (UNKNOWN, None)


def installed(name: str) -> bool:
    """Whether module `name` is installed, loaded or not."""
    return modules.load(name).state != modules.ABSENT


def places(env: Any) -> dict[str, str]:
    """The folders a Door's read and the page's acts read or write that the terminal must
    find too: the state, config and runtime folders of the connector, the core and, when
    it is installed, tunnel."""
    from moxi.paths import Layout

    names = [("the connector", "connector"), ("the core", "moxi")]
    if installed("tunnel"):
        names.append(("tunnel", "tunnel"))
    out: dict[str, str] = {}
    for words, module in names:
        layout = Layout(module)
        out[f"{words}'s state folder"] = str(layout.state_dir(env))
        out[f"{words}'s config folder"] = str(layout.config_dir(env))
        out[f"{words}'s runtime folder"] = str(layout.runtime_dir(env))
    return out


def elsewhere() -> str | None:
    """None when this page server places the connector's folders where the user's terminal
    does; else ui's line that says where they differ, or a line that says the check
    couldn't run."""
    found = modules.load("ui", interface=5)
    if not found.ok:
        return (f"This page checks with ui that it reads where your terminal does, and can't "
                f"load ui's check ({found.reason}). Run moxi connector status in a terminal.")
    try:
        return found.api.check(places)
    except ValueError as exc:
        return (f"This page can't compare where it reads with your terminal ({exc}). Run "
                "moxi connector status in a terminal.")


def _fault(kind: str, one: str, two: str, fix: str | None = None) -> dict[str, Any]:
    return {"kind": kind, "one": one, "two": two, "fix": fix}


@dataclass
class Door:
    """What one Door read found, for its faults."""

    switch: bool
    server: str
    answer: dict[str, Any] | None
    tunnel: Any
    typed: bool
    known: bool
    origin: origins.Origin | None
    has_tunnel: bool
    has_services: bool
    grants: dict[str, Any] | None = None
    rows: list[dict[str, Any]] | None = None

    @property
    def served(self) -> str | None:
        url = self.answer.get("url") if self.answer is not None else None
        return url if isinstance(url, str) and url else None

    @property
    def address(self) -> str | None:
        return self.origin.url if self.origin is not None else None

    @property
    def entry(self) -> Any:
        return None if self.tunnel in (NONE, UNREADABLE) else self.tunnel


def _still_on(door: Door) -> list[dict]:
    if door.switch or door.server != ANSWERS:
        return []
    pid = door.answer.get("pid") if door.answer else None
    end = f": end process {pid}" if isinstance(pid, int) and not isinstance(pid, bool) else ""
    return [_fault("still-on", "The connector is still running",
                   "The switch is off, and its server may still let apps in. If it answers "
                   "after the fix too, it runs outside Moxi's service" + end + ".", REINSTALL)]


def _no_answer(door: Door) -> list[dict]:
    if not door.switch or door.server != NOBODY:
        return []
    return [_fault("no-answer", "The connector's server isn't running",
                   "The switch is on, so your apps get an error at the address.", ENABLE)]


def _unknown(door: Door) -> list[dict]:
    if door.server != UNKNOWN:
        return []
    return [_fault("unknown", "The connector's server didn't answer in time",
                   "Moxi can't tell whether it is running.",
                   ENABLE if door.switch else REINSTALL)]


def _tunnel_record(door: Door) -> list[dict]:
    if door.tunnel != UNREADABLE or (door.switch and door.typed):
        return []
    return [_fault("tunnel-record", "Tunnel's record can't be read",
                   "Moxi can't tell whether a public address is set.", TUNNEL_DOCTOR)]


def _no_address(door: Door) -> list[dict]:
    if (not door.switch or door.origin is not None or door.served is not None
            or door.tunnel == UNREADABLE):
        return []
    two = "Your apps have nowhere to call."
    entry = door.entry
    if door.has_tunnel and not door.typed:
        fix = TUNNEL_REPAIR if entry is not None and entry.state != "on" else TUNNEL_ADD
        return [_fault("no-address", "The connector has no public address", two, fix)]
    return [_fault("no-address", "The connector has no public address", f"{two} {BY_HAND}")]


def _other_address(door: Door) -> list[dict]:
    if not door.switch or door.server != ANSWERS or not door.known:
        return []
    if door.served == door.address:
        return []
    two = (f"It serves {door.served}" if door.served else "It has no address yet")
    return [_fault("other-address", "The server isn't at the address that is set",
                   f"{two}; it looks again every {origins.POLL:g} s.",
                   RESTART if door.has_services else None)]


def _forwards(door: Door) -> list[dict]:
    entry = door.entry
    if door.switch or entry is None:
        return []
    return [_fault("forwards", "A public address is still set for the connector",
                   "Nothing needs it while the switch is off.",
                   TUNNEL_REPAIR if entry.state == "removing" else TUNNEL_REMOVE)]


def _port(door: Door) -> list[dict]:
    if not door.switch or door.origin is None or door.origin.port in origins.REACHED_PORTS:
        return []
    reached = ", ".join(str(p) for p in sorted(origins.REACHED_PORTS))
    return [_fault("port", f"The address uses port {door.origin.port}",
                   f"Chat apps are known to reach only port {reached}.")]


def _served_faults(door: Door) -> list[dict]:
    """`provider`, `no-tools`, `no-gate` and `row`, from the answering server's status."""
    answer = door.answer
    if not door.switch or door.server != ANSWERS or answer is None:
        return []
    out: list[dict] = []
    entries = [e for e in answer.get("providers") or () if isinstance(e, dict)]
    bad = [e for e in entries if e.get("state") in ("failed", "refused")]
    for e in bad:
        out.append(_fault("provider", f"{e.get('module')}'s tools didn't start",
                          str(e.get("why") or e.get("state"))))
    clashes = answer.get("clashes") or {}
    for name, mods in sorted(clashes.items() if isinstance(clashes, dict) else ()):
        out.append(_fault("provider", f"{name} is declared twice, so neither serves it",
                          " and ".join(str(m) for m in mods) + " declare it."))
    if not answer.get("tools"):
        out.append(_fault("no-tools", "It serves no tools",
                          "An app can sign in and find nothing to use."))
    if not answer.get("gates"):
        out.append(_fault("no-gate", "No sign-in code can be made on this machine",
                          "Nothing installed can tell your terminal from an agent session."))
    skip = {e.get("module") for e in bad}
    for row in answer.get("rows") or ():
        if not (isinstance(row, (list, tuple)) and len(row) == 3):
            continue
        name, level, text = (str(x) for x in row)
        if name in skip or name.startswith("tool ") or level not in ("warn", "fail"):
            continue
        out.append(_fault("row", name, text))
    return out


#: How the page names an app, by the connector's word for it.
APP_NAMES = {"claude": "Claude", "chatgpt": "ChatGPT", "gemini": "Gemini", "grok": "Grok"}


def named(row: dict[str, Any]) -> str:
    """How a sign-in is named: its label; without one, `<app>, <date made>`, or `key,
    <date made>`. An app with no name of its own is the name its client gave, or `an
    app`."""
    if isinstance(row.get("label"), str) and row["label"]:
        return row["label"]
    if row.get("kind") == grants.KEY:
        app = "key"
    else:
        app = APP_NAMES.get(row.get("app") or "") or row.get("client_name") or "an app"
    made = _number(row.get("made"))
    return app if made is None else f"{app}, {times.date(made)}"


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _stale(door: Door) -> list[dict]:
    if (not door.switch or door.server != ANSWERS or door.rows is None
            or door.address is None or door.served != door.address):
        return []
    stale = [r for r in door.rows if r["state"] == "live" and r["stale"]]
    keys = [r for r in stale if r["kind"] == grants.KEY]
    signins = len(stale) - len(keys)
    if not stale:
        return []
    made = " made under an old address"
    if signins and keys:
        one = (_count(signins, "sign-in was", "sign-ins were") + made + "; "
               + _count(len(keys), "key was", "keys were"))
    elif signins:
        one = _count(signins, "sign-in was", "sign-ins were") + made
    else:
        one = _count(len(keys), "key was", "keys were") + made
    why = []
    if signins:
        why.append("A sign-in: remove the connector in the app and add it again with the "
                   "new address.")
    if keys:
        why.append("A key: make a new one and give it to the app.")
    return [_fault("stale", one, " ".join(why), _key_line(keys[0]) if keys else None)]


def _key_line(key: dict[str, Any]) -> str:
    """The command that makes a new key in place of `key`, with its label and identity,
    as one line this system's shell runs as it is."""
    from moxi.terminal import pasted_line

    words = ["moxi", "connector", "key"]
    label = key.get("label")
    if isinstance(label, str) and label:
        words += [f"--label={label}"] if label.startswith("-") else ["--label", label]
    if isinstance(key.get("identity"), str) and key["identity"]:
        words += ["--identity", key["identity"]]
    return pasted_line(words)


def _grants(door: Door) -> list[dict]:
    if not door.switch or door.rows is not None:
        return []
    return [_fault("grants", "The sign-ins file can't be read from this page",
                   "The server may hold a copy it read earlier, so apps may still get in.")]


def _reuse(door: Door) -> list[dict]:
    if not door.switch or door.rows is None:
        return []
    out = []
    for row in door.rows:
        if row["state"] != "revoked" or row.get("revoked_by") != "refresh-reuse":
            continue
        revoked = _number(row.get("revoked")) or 0.0
        label = row.get("label") if isinstance(row.get("label"), str) else None

        def same(other: dict[str, Any], row=row, label=label) -> bool:
            if label:
                return other.get("label") == label
            return not other.get("label") and other.get("client") == row.get("client")

        if any(o["state"] == "live" and (_number(o.get("made")) or 0.0) > revoked
               and same(o) for o in door.rows):
            continue
        name = named(row)
        out.append(_fault("reuse", f"{name}'s sign-in was used twice, so it was revoked",
                          f"A token used twice is how a copied one shows; {name} must sign "
                          "in again. If that wasn't you signing in again, shut the door."))
    return out


#: The faults that need no call log, in the Door's order.
FAULTS = (_still_on, _no_answer, _unknown, _tunnel_record, _no_address, _other_address,
          _forwards, _port, _served_faults, _stale, _grants, _reuse)


def faults(door: Door) -> list[dict[str, Any]]:
    """Every fault of `door` that needs no call log, in the Door's order."""
    return [fault for find in FAULTS for fault in find(door)]


def _tools(answer: dict[str, Any] | None) -> list[dict[str, Any]] | None:
    if answer is None:
        return None
    out = []
    for tool in answer.get("tools") or ():
        if isinstance(tool, dict) and isinstance(tool.get("name"), str):
            title = tool.get("title")
            out.append({"name": tool["name"], "provider": str(tool.get("provider") or ""),
                        "title": title if isinstance(title, str) else None})
    return out


def _names(answer: dict[str, Any] | None, key: str) -> list[str] | None:
    if answer is None:
        return None
    return [str(name) for name in answer.get(key) or ()]


def _last_use(rows: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    used = [r for r in rows or () if _number(r.get("used")) is not None]
    if not used:
        return None
    row = max(used, key=lambda r: r["used"])
    return {"id": row["id"], "label": row["label"] if isinstance(row["label"], str) else None,
            "app": row["app"], "client_name": row["client_name"], "kind": row["kind"],
            "used": row["used"]}


def _door_answer(detail: str | None = None, **parts: Any) -> dict[str, Any]:
    return _answer(detail, **{key: parts.get(key) for key in DOOR_KEYS} | {
        "faults": parts.get("faults") or []})


def read_door() -> dict[str, Any]:
    """`/api/door`'s answer (`door`)."""
    line = elsewhere()
    if line is not None:
        return _door_answer(elsewhere=line)
    try:
        values = read_settings()
    except Unreadable:
        return _door_answer(DOOR_SETTINGS)
    tunnel = tunnel_read()
    known, found = set_origin(values, tunnel)
    typed = bool(str(values["public_url"]).strip())
    server, answer = ask_server()
    try:
        data = read_grants()
        rows = listed(data, resource=found.resource if found else None,
                      days=int(values["refresh_days"]))
    except Unreadable:
        data, rows = None, None
    door = Door(switch=bool(values["enabled"]), server=server, answer=answer, tunnel=tunnel,
                typed=typed, known=known, origin=found, has_tunnel=installed("tunnel"),
                has_services=installed("services"), grants=data, rows=rows)
    if found is None:
        source = edge = None
    elif typed:
        source, edge = "public_url", "typed"
    else:
        source, edge = "tunnel", getattr(door.entry, "provider", None)
    entry = door.entry
    return _door_answer(
        switch=door.switch, server=server, served=door.served, address=door.address,
        source=source, edge=edge, port=found.port if found else None,
        reached_ports=sorted(origins.REACHED_PORTS), local_port=int(values["port"]),
        tunnel=UNREADABLE if tunnel == UNREADABLE else ENTRY if entry is not None else NONE,
        tunnel_state=str(entry.state) if entry is not None else None,
        last_use=_last_use(rows), tools=_tools(answer), withheld=_names(answer, "withheld"),
        gates=_names(answer, "gates"), faults=faults(door))


def door(call: Any) -> dict[str, Any]:
    """`GET /api/door`: whether the door is open and working, and its faults."""
    try:
        return read_door()
    except Exception as exc:  # noqa: BLE001 - the page answers, whatever failed
        _log_once("/api/door", exc)
        return _door_answer(FAILED.format(type(exc).__name__))


__all__ = ["ANSWERS", "BY_HAND", "DOOR_SETTINGS", "Door", "ENABLE", "ENTRY", "FAILED", "FAULTS",
           "GRANTS_UNREADABLE", "NOBODY", "NONE", "REINSTALL", "RESTART", "SETTINGS_UNREADABLE",
           "TUNNEL_ADD", "TUNNEL_DOCTOR", "TUNNEL_REMOVE", "TUNNEL_REPAIR", "UNKNOWN",
           "UNREADABLE", "Unreadable", "ask_server", "door", "elsewhere", "faults",
           "installed", "listed", "places", "read_door", "read_grants", "read_settings",
           "set_origin", "signins", "tunnel_read"]
