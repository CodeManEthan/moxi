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
listens, `unknown` after `checks.ASK_WAIT` seconds or on any other error), and, while the
switch is on, the call log's digest for the last check of the address set and today's
burns; with the switch off no day file is opened. It doesn't call `doctor.take`: it builds
a `doctor.Snapshot` from those reads. Its faults, in this order (`FAULTS`): `still-on`,
`unsigned`, `no-answer`, `unknown`, `tunnel-record`, `no-address`, `other-address`,
`forwards`, `check`, `port`, `edge`, `provider`, `no-tools`, `no-gate`, `row`, `stale`,
`grants`, `burned` and `reuse`. With the switch off only `still-on`, `unknown`,
`tunnel-record` and `forwards` can show. A fault is `{kind, one, two, fix}`: what, why, and
the command that ends it, null where `two` says what to do by hand. A command that holds a
label comes from `moxi.terminal.pasted_line`, so it runs as it is in this system's shell.

`/api/calls` and `/api/refused` read a day of the call log (`day`, today by default, in
the shown zone) through the page server's one digest (`uipagedigest.shared`), which reads
each day file once, then only what was appended. A call's `ending` and a send's `sent`
are decided here, once, by `ending` and `sent`.

Like `uipage`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from moxi import modules, times

from . import calllog, checks, doctor, facilitate, grants, uipage
from . import uipagedigest as digests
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


# -- the call log's days ----------------------------------------------------------------

def asked_day(call: Any) -> str:
    """The day a read is asked for (`day`, `YYYY-MM-DD`), today when none is given. Raises
    loopback's `BadRequest` for a day that isn't a date."""
    day = call.query.get("day") if call is not None else None
    if day is None:
        return _today()
    if not calllog.is_day(day):
        raise uipage.lb.BadRequest("day", "not a YYYY-MM-DD date")
    return day


def oldest_kept(now: float | None = None) -> str:
    """The oldest UTC day file the call log keeps at `now`: older ones are pruned."""
    import datetime as dt

    when = dt.date.fromisoformat(calllog.day(time.time() if now is None else now))
    return (when - dt.timedelta(days=calllog.RETAIN_DAYS - 1)).isoformat()


def earlier(days: dict[str, digests.Day], day: str, zone: Any,
            holds: Callable[[list[digests.Day], float, float], bool]) -> list[str]:
    """The kept days before `day`, newest first, for which `holds` is true over the files
    of that day and its bounds. A day whose first or last hours fall in a pruned UTC file
    is left out."""
    import datetime as dt

    oldest = oldest_kept()
    out = []
    when = dt.date.fromisoformat(day)
    while True:
        when -= dt.timedelta(days=1)
        start, end = digests.bounds(when.isoformat(), zone)
        names = digests.files_of(start, end)
        if names[0] < oldest:
            break
        found = [days[name] for name in names if name in days]
        if found and holds(found, start, end):
            out.append(when.isoformat())
    return out


# -- /api/calls --------------------------------------------------------------------------

#: The fields of a call's row that the page words, with the type each is sent as.
CALL_FIELDS = {
    "recipients": list, "returned": int, "more_waiting": int, "cleared": int,
    "waited": float, "replied": bool, "other_unread": int, "identity": str,
    "facilitate": str,
}
#: The tools of comms whose call is a send.
SENDS = frozenset({("comms", "send"), ("comms", "send_and_wait")})
#: A send's `outcome` that says nothing went out.
NOT_SENT = frozenset({"refused", "blocked", "offline", "cache-unread"})
#: The refusals after which a send may have gone out, or that are a failure of their own.
NOT_REFUSALS = frozenset({"restarting", "hung-up", "tool-error"})


def ending(row: dict[str, Any], errors: set[str]) -> str:
    """How a call ended: `hung-up`, `cut`, `failed`, `refused` or `ok`, the first that
    holds. `errors` holds the `request` ids of the day's `tool-error` rows."""
    refusal = row.get("refusal")
    if row.get("dropped") or refusal == "hung-up":
        return "hung-up"
    if refusal == "restarting":
        return "cut"
    status = row.get("status")
    if (refusal == "tool-error" or row.get("request") in errors
            or (isinstance(status, int) and status >= 400)):
        return "failed"
    if refusal is not None or ("outcome" in row and row["outcome"] != "sent"):
        return "refused"
    return "ok"


def sent(row: dict[str, Any]) -> str | None:
    """Whether a send went out: `yes`, `no` or `maybe`; None for a call that isn't a
    send."""
    if (row.get("provider"), row.get("tool")) not in SENDS:
        return None
    outcome = row.get("outcome")
    if outcome == "sent":
        return "yes"
    if outcome in NOT_SENT:
        return "no"
    refusal = row.get("refusal")
    if outcome is None and refusal is not None and refusal not in NOT_REFUSALS:
        return "no"
    return "maybe"


def _call_fields(row: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for key, kind in CALL_FIELDS.items():
        value = row.get(key)
        if kind is list:
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                out[key] = value
        elif kind is float:
            if _number(value) is not None:
                out[key] = float(value)
        elif kind is int:
            if isinstance(value, int) and not isinstance(value, bool):
                out[key] = value
        elif isinstance(value, kind):
            out[key] = value
    return out


def _titles(answer: dict[str, Any] | None) -> dict[tuple[str, str], str]:
    return {(t["provider"], t["name"]): t["title"] for t in _tools(answer) or ()
            if t["title"] is not None}


def _call_row(row: dict[str, Any], t: float, errors: set[str], who: dict[str, dict],
              titles: dict[tuple[str, str], str]) -> dict[str, Any]:
    grant = row.get("grant") if isinstance(row.get("grant"), str) else None
    known = who.get(grant or "") or {}
    tool = row.get("tool") if isinstance(row.get("tool"), str) else None
    provider = row.get("provider") if isinstance(row.get("provider"), str) else None
    refusal = row.get("refusal")
    return {
        "at": t, "grant": grant,
        "label": known.get("label") if isinstance(known.get("label"), str) else None,
        "app": known.get("app"), "client_name": known.get("client_name"),
        "kind": known.get("kind"), "made": _number(known.get("made")),
        "tool": tool, "title": titles.get((provider or "", tool or "")),
        "provider": provider, "took_ms": _number(row.get("ms")),
        "ending": ending(row, errors), "sent": sent(row),
        "refusal": refusal if isinstance(refusal, str) else None,
        "fields": _call_fields(row),
    }


def _holds_a_call(found: list[digests.Day], start: float, end: float) -> bool:
    return any(start <= t < end for day in found for t, _ in day.calls)


def _day_calls(digest: digests.Digest, days: dict[str, digests.Day], start: float,
               end: float) -> list[tuple[float, dict[str, Any], set[str]]]:
    out = []
    for name in digests.files_of(start, end):
        day = days.get(name)
        if day is None:
            continue
        picked = [(t, at) for t, at in day.calls if start <= t < end]
        if not picked:
            continue
        rows = digest.lines(day, [at for _, at in picked])
        if rows is None or len(rows) != len(picked):
            # Replaced or cut since the digest read it: read it again, once.
            day = digest.refresh(reread=name).get(name)
            if day is None:
                continue
            picked = [(t, at) for t, at in day.calls if start <= t < end]
            rows = digest.lines(day, [at for _, at in picked]) or []
        for (t, _), row in zip(picked, rows, strict=False):
            out.append((t, row, day.errors))
    return out


def read_calls(day: str) -> dict[str, Any]:
    """`/api/calls`' answer for `day` (`calls`)."""
    values = read_settings()
    rows = listed(read_grants(), resource=None, days=int(values["refresh_days"]))
    who = {row["id"]: row for row in rows}
    _, answer = ask_server()
    titles = _titles(answer)
    digest = digests.shared()
    days = digest.refresh()
    zone = times.zone()
    start, end = digests.bounds(day, zone)
    found = _day_calls(digest, days, start, end)
    found.sort(key=lambda item: item[0], reverse=True)
    return _answer(day=day, calls=[_call_row(row, t, errors, who, titles)
                                   for t, row, errors in found],
                   earlier=earlier(days, day, zone, _holds_a_call))


def calls(call: Any) -> dict[str, Any]:
    """`GET /api/calls?day=`: the day's granted tool calls, newest first, each with how it
    ended and, for a send, whether it went out; and the kept days before it that hold a
    call."""
    day = asked_day(call)
    try:
        return read_calls(day)
    except Unreadable as exc:
        return _answer(str(exc), day=day, calls=[], earlier=[])
    except Exception as exc:  # noqa: BLE001 - the page answers, whatever failed
        _log_once("/api/calls", exc)
        return _answer(FAILED.format(type(exc).__name__), day=day, calls=[], earlier=[])


# -- /api/refused ------------------------------------------------------------------------

#: The statuses a refused kind leaves out: a call to another host name, and a slowed one,
#: which is `slowed`.
OTHER_HOST = 421
SLOWED = 429
#: The classes of calls from sign-ins that are over. An `expired` one is an app's hourly
#: renewal and is counted nowhere.
ENDED_CLASSES = frozenset({"mcp-401-ended", "mcp-401-revoked", "mcp-401-stale"})
#: The fewest calls without a sign-in in one minute that make it the busiest.
BUSIEST_FROM = 10
#: The most callbacks listed.
CALLBACKS_SHOWN = 5


def parse_class(name: str) -> tuple[str, int | None, str | None]:
    """A collapsed class as `(route, status, why)`: `mcp-401-ended` is `("mcp", 401,
    "ended")`, `register` is `("register", None, None)`."""
    route, _, rest = name.partition("-")
    status, _, why = rest.partition("-")
    return route, int(status) if status.isdigit() else None, why or None


def _counts(found: list[digests.Day], start: float, end: float) -> Counter:
    """The rows without a grant of `[start, end)`, by class: each minute's count, and each
    hourly summary whose hour starts in it."""
    out: Counter = Counter()
    for day in found:
        for (name, minute), n in day.minutes.items():
            if start <= minute * 60 < end:
                out[name] += n
        for (name, hour), n in day.hours.items():
            if start <= hour < end:
                out[name] += n
    return out


def _events(found: list[digests.Day], start: float, end: float,
            *kinds: str) -> list[tuple[float, dict[str, Any]]]:
    return sorted(((t, row) for day in found for t, row in day.events
                   if row.get("kind") in kinds and start <= t < end), key=lambda e: e[0])


def _busiest(found: list[digests.Day], start: float, end: float) -> dict[str, Any] | None:
    per: Counter = Counter()
    for day in found:
        for (name, minute), n in day.minutes.items():
            if name == "mcp-401" and start <= minute * 60 < end:
                per[minute] += n
    if not per:
        return None
    minute, n = max(per.items(), key=lambda item: (item[1], -item[0]))
    return {"at": float(minute * 60), "count": n} if n >= BUSIEST_FROM else None


def _kinds(counts: Counter, *, checks: int, misses: int) -> dict[str, int]:
    no_sign_in = bad = turned = slowed = 0
    for name, n in counts.items():
        route, status, why = parse_class(name)
        if status is None:
            continue
        if status == SLOWED:
            slowed += n
        elif status == OTHER_HOST or not 400 <= status < 500:
            continue
        elif route == "mcp" and status == 401 and why is None:
            no_sign_in += n
        elif route in ("authorize", "token"):
            bad += n
        elif route == "register":
            turned += n
    return {"no-sign-in": max(no_sign_in - checks, 0), "bad-sign-in": max(bad - misses, 0),
            "turned-away": turned, "slowed": slowed}


def _codes(misses: list[tuple[float, dict[str, Any]]], data: dict[str, Any],
           rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Wrong codes by client, the client named and never its id, newest first."""
    by: dict[Any, list[float]] = {}
    for t, row in misses:
        by.setdefault(row.get("client"), []).append(t)
    live = {row.get("client") for row in rows if row["state"] == "live"}
    out = []
    for client, ts in by.items():
        known = data["clients"].get(client) if isinstance(client, str) else None
        meta = (known or {}).get("metadata") or {}
        out.append({"client_name": grants._shown(meta.get("client_name")),
                    "registered": _number((known or {}).get("registered")),
                    "signed_in": client in live, "misses": len(ts), "first": ts[0],
                    "last": ts[-1]})
    out.sort(key=lambda c: c["last"], reverse=True)
    return out


def _dropped(row: dict[str, Any]) -> list[str | None]:
    dropped = row.get("dropped")
    if isinstance(dropped, list) and all(label is None or isinstance(label, str)
                                         for label in dropped):
        return dropped
    return []


def _burns(events: list[tuple[float, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Burns that dropped a code, newest first."""
    return [{"at": t, "dropped": dropped} for t, row in reversed(events)
            if (dropped := _dropped(row))]


def _callbacks(registers: list[tuple[float, dict[str, Any]]]) -> list[dict[str, Any]]:
    """The return addresses registrations were refused for, one per client name and
    address, newest first, `CALLBACKS_SHOWN` at most."""
    newest: dict[tuple[Any, str], float] = {}
    for t, row in registers:
        dropped = row.get("dropped")
        if row.get("kept") != 0 or not isinstance(dropped, list):
            continue
        name = row.get("client_name") if isinstance(row.get("client_name"), str) else None
        for address in dropped:
            if isinstance(address, str) and address:
                newest[(name, address)] = max(t, newest.get((name, address), t))
    pairs = sorted(newest.items(), key=lambda item: item[1], reverse=True)
    return [{"client_name": name, "app_address": address, "at": t}
            for (name, address), t in pairs[:CALLBACKS_SHOWN]]


def _checks_refused(found: list[digests.Day], start: float, end: float) -> int:
    return sum(1 for day in found for t in day.unsigned_refused if start <= t < end)


def _holds_a_refusal(found: list[digests.Day], start: float, end: float) -> bool:
    counts = _counts(found, start, end)
    misses = len(_events(found, start, end, "code-miss"))
    kinds = _kinds(counts, checks=_checks_refused(found, start, end), misses=misses)
    return (any(kinds.values()) or misses > 0
            or any(counts[name] for name in ENDED_CLASSES)
            or bool(_events(found, start, end, "code-burned"))
            or bool(_callbacks(_events(found, start, end, "register"))))


def read_refused(day: str) -> dict[str, Any]:
    """`/api/refused`' answer for `day` (`refused`)."""
    values = read_settings()
    data = read_grants()
    rows = listed(data, resource=None, days=int(values["refresh_days"]))
    days = digests.shared().refresh()
    zone = times.zone()
    start, end = digests.bounds(day, zone)
    found = [days[name] for name in digests.files_of(start, end) if name in days]
    counts = _counts(found, start, end)
    misses = _events(found, start, end, "code-miss")
    return _answer(
        day=day,
        kinds=_kinds(counts, checks=_checks_refused(found, start, end), misses=len(misses)),
        ended_calls=sum(counts[name] for name in ENDED_CLASSES),
        busiest=_busiest(found, start, end),
        codes=_codes(misses, data, rows),
        burns=_burns(_events(found, start, end, "code-burned")),
        callbacks=_callbacks(_events(found, start, end, "register")),
        earlier=earlier(days, day, zone, _holds_a_refusal))


def _no_refused(detail: str, day: str) -> dict[str, Any]:
    return _answer(detail, day=day, kinds=None, ended_calls=None, busiest=None, codes=[],
                   burns=[], callbacks=[], earlier=[])


def refused(call: Any) -> dict[str, Any]:
    """`GET /api/refused?day=`: what the door turned away on `day`, by kind, each request
    once and none of the door's own check; the calls from sign-ins that are over; the
    busiest minute; wrong codes by client; burns that dropped codes; the return addresses
    registrations were refused for; and the kept days before it that hold a refusal."""
    day = asked_day(call)
    try:
        return read_refused(day)
    except Unreadable as exc:
        return _no_refused(str(exc), day)
    except Exception as exc:  # noqa: BLE001 - the page answers, whatever failed
        _log_once("/api/refused", exc)
        return _no_refused(FAILED.format(type(exc).__name__), day)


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
        return ("This page couldn't load ui's place check. Run moxi connector status "
                "in a terminal.")
    try:
        return found.api.check(places)
    except ValueError as exc:
        _log_once("/api/door", exc)
        return ("This page can't compare where it reads with your terminal. Run moxi "
                "connector status in a terminal.")


def _fault(kind: str, one: str, two: str, fix: str | None = None) -> dict[str, Any]:
    return {"kind": kind, "one": one, "two": two, "fix": fix}


@dataclass
class Door:
    """What one Door read found, for its faults."""

    snapshot: doctor.Snapshot
    server: str
    tunnel: Any
    known: bool
    has_tunnel: bool
    has_services: bool
    rows: list[dict[str, Any]] | None = None
    #: The grants file as read, or None when it can't be.
    data: dict[str, Any] | None = None
    #: The newest check row of the address set, with its time; None for none or while
    #: the switch is off.
    last_check: tuple[float, dict[str, Any]] | None = None
    #: Today's burns, each with its time, and the sign-in events before each that tell
    #: who typed the wrong codes and whether a code was redeemed.
    burns: list[tuple[float, dict[str, Any]]] = field(default_factory=list)
    events: list[tuple[float, dict[str, Any]]] = field(default_factory=list)

    @property
    def check_failed(self) -> bool:
        return self.last_check is not None and not self.last_check[1].get("passed")

    @property
    def served(self) -> str | None:
        answer = self.snapshot.answer
        url = answer.get("url") if answer is not None else None
        return url if isinstance(url, str) and url else None

    @property
    def address(self) -> str | None:
        origin = self.snapshot.origin
        return origin.url if origin is not None else None


def _still_on(door: Door) -> list[dict]:
    if door.snapshot.switch or door.server != ANSWERS:
        return []
    answer = door.snapshot.answer
    pid = answer.get("pid") if answer else None
    end = f": end process {pid}" if isinstance(pid, int) and not isinstance(pid, bool) else ""
    return [_fault("still-on", "The connector is still running",
                   "The switch is off, and its server may still let apps in. If it answers "
                   "after the fix too, it runs outside Moxi's service" + end + ".", REINSTALL)]


def _no_answer(door: Door) -> list[dict]:
    if not door.snapshot.switch or door.server != NOBODY:
        return []
    return [_fault("no-answer", "The connector's server isn't running",
                   "The switch is on, so your apps get an error at the address.", ENABLE)]


def _unknown(door: Door) -> list[dict]:
    if door.server != UNKNOWN:
        return []
    return [_fault("unknown", "The connector's server didn't answer in time",
                   "Moxi can't tell whether it is running.",
                   ENABLE if door.snapshot.switch else REINSTALL)]


def _tunnel_record(door: Door) -> list[dict]:
    if door.tunnel != UNREADABLE or (door.snapshot.switch and door.snapshot.public_url.strip()):
        return []
    return [_fault("tunnel-record", "Tunnel's record can't be read",
                   "Moxi can't tell whether a public address is set.", TUNNEL_DOCTOR)]


def _no_address(door: Door) -> list[dict]:
    if (not door.snapshot.switch or door.snapshot.origin is not None or door.served is not None
            or door.tunnel == UNREADABLE):
        return []
    two = "Your apps have nowhere to call."
    entry = door.snapshot.address
    if door.has_tunnel and not door.snapshot.public_url.strip():
        fix = TUNNEL_REPAIR if entry is not None and entry.state != "on" else TUNNEL_ADD
        return [_fault("no-address", "The connector has no public address", two, fix)]
    return [_fault("no-address", "The connector has no public address", f"{two} {BY_HAND}")]


def _other_address(door: Door) -> list[dict]:
    if not door.snapshot.switch or door.server != ANSWERS or not door.known:
        return []
    if door.served == door.address:
        return []
    two = (f"It serves {door.served}" if door.served else "It has no address yet")
    return [_fault("other-address", "The server isn't at the address that is set",
                   f"{two}; it looks again every {origins.POLL:g} s.",
                   RESTART if door.has_services else None)]


def _forwards(door: Door) -> list[dict]:
    entry = door.snapshot.address
    if door.snapshot.switch or entry is None:
        return []
    return [_fault("forwards", "A public address is still set for the connector",
                   "Nothing needs it while the switch is off.",
                   TUNNEL_REPAIR if entry.state == "removing" else TUNNEL_REMOVE)]


def _port(door: Door) -> list[dict]:
    row = door.snapshot.port_row()
    if row is None or row.state != "warn":
        return []
    origin = door.snapshot.origin
    assert origin is not None
    reached = ", ".join(str(p) for p in sorted(origins.REACHED_PORTS))
    return [_fault("port", f"The address uses port {origin.port}",
                   f"Chat apps are known to reach only port {reached}.")]


def _served_faults(door: Door) -> list[dict]:
    """`provider`, `no-tools`, `no-gate` and `row`, from the answering server's status."""
    providers = door.snapshot.provider_status()
    if providers is None:
        return []
    out: list[dict] = []
    for e in providers.failed:
        out.append(_fault("provider", f"{e.get('module')}'s tools didn't start",
                          str(e.get("why") or e.get("state"))))
    for name, mods in providers.clashes:
        out.append(_fault("provider", f"{name} is declared twice, so neither serves it",
                          " and ".join(str(m) for m in mods) + " declare it."))
    if not providers.answer.get("tools"):
        out.append(_fault("no-tools", "It serves no tools",
                          "An app can sign in and find nothing to use."))
    if providers.gate_row().state == "fail":
        out.append(_fault("no-gate", "No sign-in code can be made on this machine",
                          "Nothing installed can tell your terminal from an agent session."))
    out.extend(_fault("row", row.name, row.detail)
               for row in providers.reported_rows() if row.state in ("warn", "fail"))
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
    if (not door.snapshot.switch or door.server != ANSWERS or door.rows is None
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
    if not door.snapshot.switch or door.rows is not None:
        return []
    return [_fault("grants", "The sign-ins file can't be read from this page",
                   "The server may hold a copy it read earlier, so apps may still get in.")]


def _reuse(door: Door) -> list[dict]:
    if not door.snapshot.switch or door.rows is None:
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


#: The fix of a fault that comes from the last check.
CHECK = "moxi connector check"


def _unsigned_got_in(door: Door) -> bool:
    if door.last_check is None:
        return False
    status = door.last_check[1].get("unsigned_status")
    return isinstance(status, int) and not isinstance(status, bool) and 200 <= status < 300


def _unsigned(door: Door) -> list[dict]:
    if not door.snapshot.switch or not _unsigned_got_in(door):
        return []
    t, row = door.last_check  # type: ignore[misc]
    return [_fault("unsigned", "A call without a sign-in wasn't refused",
                   f"The check at {times.moment(t)} got status {row['unsigned_status']}. "
                   "If you don't know why, shut the door.", CHECK)]


def step_words(row: dict[str, Any]) -> str:
    """What a failed check's step did, in the page's words."""
    failed = row.get("failed")
    if failed == "register":
        return "the connector's server didn't take the check"
    if failed == "reach":
        return "the address didn't reach this connector"
    if failed == "unsigned":
        status = row.get("unsigned_status")
        if not isinstance(status, int) or isinstance(status, bool):
            return "the call without a sign-in didn't connect"
        if 200 <= status < 300:
            return "a call without a sign-in was answered, not refused"
        return f"the call without a sign-in got status {status}, not the refusal an app needs"
    return f"it failed at its {failed} step" if isinstance(failed, str) else "it failed"


def _check(door: Door) -> list[dict]:
    if not door.snapshot.switch or not door.check_failed or _unsigned_got_in(door):
        return []
    t, row = door.last_check  # type: ignore[misc]
    return [_fault("check", "The last check failed",
                   f"At {times.moment(t)}, {step_words(row)}.", CHECK)]


def _edge(door: Door) -> list[dict]:
    edge = door.snapshot.edge
    if (not door.snapshot.switch or edge not in ("cloudflare", "typed")
            or door.check_failed):
        return []
    one = ("Cloudflare stands in front of the address" if edge == "cloudflare" else
           "You typed the address, so Moxi can't see what stands in front of it")
    if door.last_check is None:
        two = "No check has run."
    else:
        two = f"The last check passed, at {times.moment(door.last_check[0])}."
    return [_fault("edge", one, two, CHECK)]


def _client_name(data: dict[str, Any] | None, client: Any) -> str:
    known = (data or {}).get("clients", {}).get(client) if isinstance(client, str) else None
    name = grants._shown(((known or {}).get("metadata") or {}).get("client_name"))
    return name or "an app"


def _burn_fix(t: float, label: str, events: list[tuple[float, dict[str, Any]]]) -> str | None:
    """Make a command for the dropped code using its mint record within the code's life."""
    from moxi.terminal import pasted_line

    from .codes import LIFE

    mint = next((row for at, row in reversed(events)
                 if t - LIFE < at <= t and row.get("kind") == "code-minted"
                 and row.get("label") == label), None)
    if mint is None:
        return None

    words = ["moxi", "connector", "code"]
    words += [f"--label={label}"] if label.startswith("-") else ["--label", label]
    identity = mint.get("identity")
    if isinstance(identity, str) and identity:
        words.extend(["--identity", identity])
    return pasted_line(words)


def _dropped_words(labels: list[str], unlabelled: int) -> str:
    parts = []
    if len(labels) == 1:
        parts.append(f"{labels[0]}'s code")
    elif labels:
        parts.append(f"the codes of {', '.join(labels[:-1])} and {labels[-1]}")
    if unlabelled == 1:
        parts.append("a code without a label")
    elif unlabelled:
        parts.append(f"{unlabelled} codes without a label")
    return " and ".join(parts)


def _burned(door: Door) -> list[dict]:
    if not door.snapshot.switch or not door.burns:
        return []
    from .codes import BURN_WINDOW

    t, row = next((event for event in reversed(door.burns) if _dropped(event[1])),
                  door.burns[-1])
    dropped = _dropped(row)
    labels = [label for label in dropped if label]
    one = "Many wrong sign-in codes were typed"
    if dropped:
        whose = _dropped_words(labels, len(dropped) - len(labels))
        verb = "was" if len(dropped) == 1 else "were"
        one += f", so {whose} {verb} dropped"
    misses = [(m, r) for m, r in door.events
              if r.get("kind") == "code-miss" and t - BURN_WINDOW < m <= t]
    by: dict[str, int] = {}
    for _, r in misses:
        name = _client_name(door.data, r.get("client"))
        by[name] = by.get(name, 0) + 1
    if by:
        who = ", ".join(f"{name} typed {n}" for name, n in by.items())
        two = f"{who}, over {times.duration(t - misses[0][0])}, until {times.moment(t)}."
    else:
        two = f"The burn was recorded at {times.moment(t)}."
    if not any(r.get("kind") == "code-redeemed" and t - BURN_WINDOW < m <= t
               for m, r in door.events):
        two += " Nobody got in."
    fix = _burn_fix(t, labels[0], door.events) if len(dropped) == len(labels) == 1 else None
    if dropped and fix is None:
        two += " Make a new code for each app you still want to sign in."
    return [_fault("burned", one, two, fix)]


#: The Door's faults, in its order.
FAULTS = (_still_on, _unsigned, _no_answer, _unknown, _tunnel_record, _no_address,
          _other_address, _forwards, _check, _port, _edge, _served_faults, _stale, _grants,
          _burned, _reuse)


def faults(door: Door) -> list[dict[str, Any]]:
    """Every fault of `door`, in the Door's order."""
    return [fault for find in FAULTS for fault in find(door)]


def _log_facts(address: str | None) -> tuple[tuple[float, dict[str, Any]] | None,
                                             list[tuple[float, dict[str, Any]]],
                                             list[tuple[float, dict[str, Any]]]]:
    """From the digest: the newest check of `address`, today's burns, and sign-in events
    from today and the window before it that can explain a burn."""
    from .codes import BURN_WINDOW, LIFE

    days = digests.shared().refresh()
    last = None
    if address is not None:
        for day in days.values():
            found = day.checks.get(address)
            if found is not None and (last is None or found[0] >= last[0]):
                last = found
    start, end = digests.bounds(_today())
    since = start - max(BURN_WINDOW, LIFE)
    found_days = [days[name] for name in digests.files_of(since, end)
                  if name in days]
    burns = _events(found_days, start, end, "code-burned")
    events = _events(found_days, since, end, "code-minted", "code-miss", "code-redeemed")
    return last, burns, events


def _last_check(found: tuple[float, dict[str, Any]] | None) -> dict[str, Any] | None:
    if found is None:
        return None
    t, row = found
    status = row.get("unsigned_status")
    return {"at": t, "passed": bool(row.get("passed")),
            "failed": row.get("failed") if isinstance(row.get("failed"), str) else None,
            "unsigned_status": status if isinstance(status, int)
            and not isinstance(status, bool) else None}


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
    server, answer = ask_server()
    data: dict[str, Any] | None
    try:
        data = read_grants()
        rows = listed(data, resource=found.resource if found else None,
                      days=int(values["refresh_days"]))
    except Unreadable:
        data, rows = None, None
    switch = bool(values["enabled"])
    # With the switch off no day file is opened.
    last, burns, events = _log_facts(found.url if found else None) if switch else (
        None, [], [])
    entry = None if tunnel in (NONE, UNREADABLE) else tunnel
    snap = doctor.Snapshot(switch=switch, port=int(values["port"]),
                           public_url=str(values["public_url"]), address=entry, origin=found,
                           answer=answer, error=None,
                           last_check=dict(last[1]) if last else None, last_call=None,
                           grants=None)
    door = Door(snapshot=snap, server=server, tunnel=tunnel, known=known,
                has_tunnel=installed("tunnel"), has_services=installed("services"), rows=rows,
                data=data, last_check=last, burns=burns, events=events)
    return _door_answer(
        switch=snap.switch, server=server, served=door.served, address=door.address,
        source=snap.source, edge=snap.edge, port=found.port if found else None,
        reached_ports=sorted(origins.REACHED_PORTS), local_port=snap.port,
        tunnel=UNREADABLE if tunnel == UNREADABLE else ENTRY if entry is not None else NONE,
        tunnel_state=str(entry.state) if entry is not None else None,
        last_use=_last_use(rows), last_check=_last_check(last), tools=_tools(answer), withheld=_names(answer, "withheld"),
        gates=_names(answer, "gates"), faults=faults(door))


def door(call: Any) -> dict[str, Any]:
    """`GET /api/door`: whether the door is open and working, and its faults."""
    try:
        return read_door()
    except Exception as exc:  # noqa: BLE001 - the page answers, whatever failed
        _log_once("/api/door", exc)
        return _door_answer(FAILED.format(type(exc).__name__))


__all__ = ["ANSWERS", "BUSIEST_FROM", "BY_HAND", "CALLBACKS_SHOWN", "CALL_FIELDS", "CHECK",
           "DOOR_SETTINGS", "Door", "ENABLE", "ENDED_CLASSES", "ENTRY", "FAILED", "FAULTS",
           "GRANTS_UNREADABLE", "NOBODY", "NONE", "NOT_REFUSALS", "NOT_SENT", "OTHER_HOST",
           "REINSTALL", "RESTART", "SENDS", "SETTINGS_UNREADABLE", "SLOWED", "TUNNEL_ADD",
           "TUNNEL_DOCTOR", "TUNNEL_REMOVE", "TUNNEL_REPAIR", "UNKNOWN", "UNREADABLE",
           "Unreadable", "ask_server", "asked_day", "calls", "door", "earlier", "elsewhere",
           "ending", "faults", "installed", "listed", "oldest_kept", "parse_class", "places",
           "read_calls", "read_door", "read_grants", "read_refused", "read_settings",
           "refused", "sent", "set_origin", "signins", "step_words", "tunnel_read"]
