"""The handlers of usage's page, the pass it starts, and the poller that feeds its stream.

**Reads.** Each read is a plain `def`, run on one of the page server's worker threads,
and thin over `moxi_usage.api`: it calls `limits()` or `report()`, takes `as_dict()`, and
cuts the answer to its route's declared shape. It runs no SQL of its own; a session's
context and what resuming it would cost come from `moxi_usage.reports.session_contexts`,
one read per session sent (per session of the range when `/api/sessions` sorts by
context), and
one opened window from `moxi_usage.limits.window`, which writes nothing. The restart
point is worked out live from one reader's calls as the index holds them: one reader's
for `/api/restart-point`, and each session's main reader's for the `marks` of the rows
`/api/sessions` sends and of `/api/session` (`moxi_usage.reports.session_points`, one
read of the files table for all of them and one read of each session's calls).

**Names.** An answer that names sessions asks the sessions module what names them, once,
for the sessions it sends (for every session of the range when `/api/sessions` finds by
`q`): `session_facts` of sessions' interface 5, in chunks of `FACTS_MAX`, over the roots
this process lists. A session it holds takes its name, folder and start from there. One whose
record is gone keeps its figures and takes the folder and the first request's time the
index holds. When the sessions module cannot be asked, or the call raises, the failure
is logged once per class, every session of that answer has a null name, start and
`known`, and the answer still goes out.
Every report is read with `fresh=False`, so a read never runs a pass and never waits on
the index's lock; its `index.note` says it read the index as it is. Each report's answer, the
status, the limits and an opened window carry `today`, the page server's date in the shown zone. Where the API's
answer holds a map with open keys, the cut turns it into a list of `{name, value}` rows
(a report's `filters`, a lane's `held_reasons`, the dollar figures `limits.dollars`
finds in a window's `extra`) or leaves it out (a price's `source`, any lane fact not
declared). An argument the API refuses (`ReportError`), an index written by a newer usage
(`StoreTooNew`) and a config usage can't read are a 422 with the error's text.

**Skill loads.** `GET /api/skill-loads` reads the `skills` report as every read does, and
adds `running`, whether a pass this server started runs now, so a page that finds the
count old asks `POST /api/pass` only when none runs.

**The pass.** `POST /api/pass` starts `report("status", fresh=True)`, which runs the pass,
through `moxi.aio.offload`, holds `busy("pass")` until it ends, and answers at once with
`{started, running}`. While a pass it started runs, a second call starts nothing. With no
index, or an index at another version, it is refused (422) with the API's own note, which
names `moxi usage index`: a first build or a migration never runs in the page server. A
pass over more than `index.POOL_ABOVE` new sources reads them on the pass's process pool,
as it does from the command line. The `index` topic is published when a pass starts and
when it ends: `{running, last_pass, note}`, where `note` is the report's note or what
stopped the pass.

**A model price.** `POST /api/model-price` reads the user's model rows from a config
draft, writes one exact row (replacing the prices of a row for the same model), drafts
that change against the same file stamp, and writes it with that stamp. Every price box
needs a number. A concurrent edit is a 409 and every refusal writes nothing.

**The stream.** One stream route carries two topics, `limits` (`/api/limits`'s value
without `now`, gathered with the Codex pull that route leaves out) and `index`. The
`limits` topic is fed by one poller, an asyncio task
started by the first call to the stream route and run for the page server's life; loopback
stops an idle server once nothing is open, and a Codex pull stays bounded by
`limits.codex_pull_after_s`. It gathers at once and then every `PERIOD` seconds, and its
`Snapshot` publishes only when the windows changed; a window's age is left to the page,
worked out from `seen_at` (or `observed_at` when the reading was not reported again),
so time passing alone changes nothing. The poller survives
every exception: a failed gather is logged once per class and the next period gathers
again.

Like `page`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import logging
import math
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import moxi.config
import moxi.store
from moxi import aio, modules

from . import api, reports, settings, store
from . import limits as plan
from .limits import dollars
from .page import FIND_MIN_CHARS, HARNESSES, LIMIT_HARNESSES, TOP_DEFAULT, USED_MAX, WINDOW

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"usage's page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: Seconds between the limits poller's gathers.
PERIOD = 60.0
TOPICS = ("limits", "index")
#: The days `/api/cost` covers: today and the six before it.
COST_DAYS = 7
#: The most `(harness, session)` pairs one call of sessions' `session_facts` takes.
FACTS_MAX = 200

log = logging.getLogger("moxi.usage.page")

_logged: set[type] = set()
_logged_lock = threading.Lock()
#: The errors a read or the pass answers with their own text: each says what to fix.
_OWN_WORDS = (api.ReportError, moxi.store.StoreError, moxi.config.ConfigError)


def _log_once(err: BaseException, what: str) -> None:
    with _logged_lock:
        first = type(err) not in _logged
        _logged.add(type(err))
    if first:
        log.error("%s (%s)", what, type(err).__name__, exc_info=err)


# --- values cut to their declared types ----------------------------------------------------

def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _str(value: Any) -> str | None:
    if value is None:
        return None
    return value if isinstance(value, str) else str(value)


def _words(value: Any) -> list[str]:
    return [str(item) for item in value or ()]


def _named(found: Mapping[str, Any], cut: Callable[[Any], Any]) -> list[dict[str, Any]]:
    return [{"name": str(name), "value": cut(value)} for name, value in found.items()]


# --- reports -------------------------------------------------------------------------------

_SUM_NAMES = ("requests", "input", "fresh_input", "cache_read", "cache_write",
              "cache_write_1h", "output", "tokens", "unpriced_tokens", "unknown_rows")


def _sums(row: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {name: _int(row.get(name)) or 0 for name in _SUM_NAMES}
    out["cost"] = _num(row.get("cost"))
    out["complete"] = bool(row.get("complete", True))
    out["harness_cost"] = _num(row.get("harness_cost"))
    out["unknown"] = _words(row.get("unknown"))
    return out


def _row_sums(row: Mapping[str, Any]) -> dict[str, Any]:
    return {**_sums(row), "unpriced_models": _words(row.get("unpriced_models")),
            "rules": _words(row.get("rules"))}


def _index(found: Mapping[str, Any]) -> dict[str, Any]:
    return {"passed": bool(found.get("passed")), "last_pass": _num(found.get("last_pass")),
            "note": _str(found.get("note"))}


def _today() -> dt.date:
    import time

    from moxi import times

    return dt.date.fromisoformat(times.day(time.time()))


def _home() -> str | None:
    """The account's home folder, or None when it cannot be said."""
    try:
        return str(Path.home())
    except RuntimeError:
        return None


def _report(answer: Mapping[str, Any], rows: list[dict[str, Any]],
            total: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "today": _today().isoformat(),
        "since": _num(answer.get("since")),
        "until": _num(answer.get("until")),
        "tz": str(answer.get("tz") or "local"),
        "filters": _named(answer.get("filters") or {}, str),
        "rows": rows,
        "total": _sums(answer.get("total") or {}) if total is None else total,
        "unpriced_models": _words(answer.get("unpriced_models")),
        "rules": _words(answer.get("rules")),
        "index": _index(answer.get("index") or {}),
    }


def _places(value: Any) -> list[str] | None:
    # A `project` or `folder` the page sends: one key, or several on lines of their own.
    if not value:
        return None
    return [key for key in value.split("\n") if key] or None


def _bound(value: Any) -> str | None:
    """A `since` or `until` the page sends: a date, which the report cuts in its zone, or
    a time, which names its own offset; an empty one leaves that end open. A time with no
    offset is refused: the zone it would be read in is the page server's, which the page
    cannot see."""
    if not value or len(value) <= 10:
        return value or None
    try:
        moment = dt.datetime.fromisoformat(value)
    except ValueError:
        raise lb.Refused(f"{value!r} is not a date (YYYY-MM-DD) or a time (ISO 8601 with "
                         "its offset)") from None
    if moment.tzinfo is None:
        raise lb.Refused(f"{value!r} is a time with no offset; give one, as in "
                         "2026-10-01T09:00:00+02:00")
    return value


def _read(kind: str, query: Mapping[str, Any], **given: Any) -> dict[str, Any]:
    """`report(kind)` over the index as it is, with the route's filters, as a dict."""
    args = {"since": _bound(query.get("since")), "until": _bound(query.get("until")),
            "harness": query.get("harness"), "project": _places(query.get("project")),
            "work_dir": _places(query.get("folder")), "model": query.get("model"),
            "tz": "UTC" if query.get("utc") else None}
    args.update(given)
    try:
        return api.report(kind, fresh=False, **args).as_dict()
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None


def _period_row(row: Mapping[str, Any]) -> dict[str, Any]:
    period = row.get("day", row.get("month"))
    return {"period": _str(period), "model": _str(row.get("model")), **_row_sums(row)}


def daily(call: Any) -> dict[str, Any]:
    """`GET /api/daily`: tokens and cost by day (or by month, `by=month`) and model."""
    by = call.query.get("by") or "day"
    answer = _read("daily" if by == "day" else "monthly", call.query)
    return {**_report(answer, [_period_row(row) for row in answer["rows"]]), "by": by}


# --- what names a session ------------------------------------------------------------------

_Key = tuple[str, str | None]


def _session_facts(keys: list[tuple[str, str]]) -> Mapping[str, Any]:
    """The sessions module's `session_facts(keys)`, through its interface 5."""
    found = modules.load("sessions", interface=5)
    if not found.ok:
        raise RuntimeError(f"the sessions module can't name sessions: {found.reason}")
    return found.api.session_facts(keys)


def _origins(keys: list[tuple[str | None, str]]) -> dict[Any, dict[str, Any] | None]:
    try:
        return reports.session_origins(keys)
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None


_Named = tuple[dict[_Key, Mapping[str, Any]], set[str]]


def _names(keys: list[_Key]) -> _Named:
    """What the sessions module says of `keys`, asked in chunks of `FACTS_MAX`: the item
    of each pair it holds, and the harnesses whose roots it listed whole. Nothing is asked
    for no keys. When a call raises, which is logged once per class, nothing is answered
    for any pair and no harness was listed whole."""
    items: dict[_Key, Mapping[str, Any]] = {}
    unlisted: set[str] = set()
    if not keys:
        return items, set()
    try:
        for n in range(0, len(keys), FACTS_MAX):
            answer = _session_facts(keys[n:n + FACTS_MAX])
            unlisted |= {root["harness"] for root in answer["roots"]}
            for item in answer["sessions"]:
                items.setdefault((item["harness"], item["session"]), item)
    except Exception as exc:
        _log_once(exc, "the sessions of an answer could not be named")
        return {}, set()
    return items, set(HARNESSES) - unlisted


def _name_keys(pairs: Iterable[_Key]) -> list[_Key]:
    """The pairs the sessions module can be asked of, each once, in order."""
    return list(dict.fromkeys((harness, sid) for harness, sid in pairs
                              if sid is not None and harness in HARNESSES))


def _refs(pairs: Iterable[_Key], *, work_dirs: Iterable[_Key] = (),
          named: _Named | None = None) -> Callable[..., dict[str, Any]]:
    """What names the sessions of one answer: a function giving the reference of one
    `(harness, session id)` of `pairs`, with the `cwd` the index gave its row.

    The sessions module is asked once, for every pair that has a session id, and not at
    all when none has. A pair it answers is `known` and takes its name, folder and start
    from there. A pair it does not answer, of a harness whose roots it listed whole, is
    a session whose record is gone: `known` is false and its start is the first request
    the index holds for it. Any other pair was not looked for and has a null `known`,
    name and start: one of a harness whose root was not listed whole, one with no
    session id, and every pair when the call raises, which is logged once per class.
    A folder the sessions module did not give is the row's `cwd`; `work_dirs` names the
    pairs that come with no `cwd`, whose folder the index is asked for. `named` is what
    the sessions module already said of these pairs and maybe more (`_names`), so it is
    not asked again."""
    keys = _name_keys(pairs)
    items, looked = _names(keys) if named is None else named
    gone = {key for key in keys if key not in items and key[0] in looked}
    origins = _origins(sorted(gone | (set(work_dirs) & set(keys))))

    def ref(harness: str, session_id: str | None, cwd: str | None = None) -> dict[str, Any]:
        key = (harness, session_id)
        item, origin = items.get(key), origins.get(key) or {}
        name = started = known = None
        work_dir = cwd if cwd is not None else origin.get("cwd")
        if item is not None:
            known = True
            name = item.get("name") if isinstance(item.get("name"), str) else None
            started = _num(item.get("started"))
            if isinstance(item.get("folder"), str):
                work_dir = item["folder"]
        elif key in gone:
            known, started = False, _num(origin.get("first_ts"))
        return {"harness": harness, "session_id": session_id, "name": name or None,
                "folder": _str(work_dir), "started": started, "known": known}

    return ref


def _session_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"harness": str(row.get("harness")), "session_id": _str(row.get("session_id")),
            "name": None, "folder": None, "started": None, "known": None,
            "cwd": _str(row.get("cwd")), "project": _str(row.get("project")),
            "models": _words(row.get("models")), "first_ts": _num(row.get("first_ts")),
            "last_ts": _num(row.get("last_ts")), "turns": _int(row.get("turns")) or 0,
            "subagent_share": _share(row), "context": None, "marks": [],
            "marks_reason": None, **_row_sums(row)}


def _share(row: Mapping[str, Any]) -> float | None:
    """The part of a session's cost its subagents ran up: 0 when the cost is 0, None
    when either cost is not known."""
    whole, part = _num(row.get("cost")), _num(row.get("subagent_cost"))
    if whole is None or part is None:
        return None
    return part / whole if whole > 0 else 0.0


def _by_cost(row: Mapping[str, Any]) -> tuple:
    """The sessions' order: cost, the dearest first and an unpriced one last; then
    tokens, the most first; then harness and session id, a row with no id after those
    with one, by its first request and folder."""
    cost, sid, first = row["cost"], row["session_id"], row["first_ts"]
    return (cost is None, -(cost or 0.0), -row["tokens"], row["harness"], sid is None,
            sid or "", first is None, first or 0.0, row["cwd"] or "")


def _tie(row: Mapping[str, Any]) -> tuple:
    """The order of rows of one value in `/api/sessions`: by session id, then harness; a
    row with no id after those with one, by its first request and folder."""
    sid, first = row["session_id"], row["first_ts"]
    return (sid is None, sid or "", row["harness"], first is None, first or 0.0, row["cwd"] or "")


def _sort_value(row: Mapping[str, Any], sort: str) -> Any:
    """The value of `row` a sort by `sort` orders by; None for a row that has none."""
    if sort == "started":
        return row["first_ts"]
    if sort == "active":
        first, last = row["first_ts"], row["last_ts"]
        return None if first is None or last is None else last - first
    if sort == "project":
        return row["project"] or row["cwd"]
    if sort == "context":
        return None if row["context"] is None else row["context"]["tokens"]
    return row[sort]


def _sorted(rows: list[dict[str, Any]], sort: str, order: str) -> list[dict[str, Any]]:
    """The rows by `sort`, the least first with `order` `asc`, else the most first; a
    row with no value for it comes last either way, and rows of one value keep `_tie`'s
    order either way."""
    rows = sorted(rows, key=_tie)
    have = [row for row in rows if _sort_value(row, sort) is not None]
    have.sort(key=lambda row: _sort_value(row, sort), reverse=order == "desc")
    return have + [row for row in rows if _sort_value(row, sort) is None]


def _resume(found: Any) -> dict[str, Any]:
    out = found.as_dict()
    return {"dollars": _num(out["dollars"]), "write": str(out["write"]),
            "model": _str(out["model"]), "reason": _str(out["reason"])}


def _context(found: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if found is None or _int(found.get("tokens")) is None:
        return None
    return {"tokens": _int(found["tokens"]), "window": _int(found.get("window")),
            "resume": _resume(found["resume"])}


def _contexts(keys: list[tuple[str | None, str]]) -> dict[tuple[str | None, str], Any]:
    try:
        return reports.session_contexts(keys, resume=True)
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None


def _put_contexts(rows: list[dict[str, Any]]) -> None:
    """Sets each row's `context`, read in one index connection, one read per row with a
    session id."""
    found = _contexts([(row["harness"], row["session_id"]) for row in rows
                       if row["session_id"] is not None])
    for row in rows:
        row["context"] = _context(found.get((row["harness"], row["session_id"])))


def _marks(found: Any) -> tuple[list[dict[str, Any]], str | None]:
    """A session's marks from its restart point (`thresholds.Point`), as a row carries
    them: each mark the point gives, `{mark, tokens}` in `thresholds.MARKS`' order, and
    None; or none and why, the point's own reason (`NO_READER` when the index holds no
    requests of the session's main reader)."""
    from . import thresholds

    if found is None:
        return [], NO_READER
    out = []
    for name in thresholds.MARKS:
        each = found.marks.get(name)
        tokens = None if each is None else _int(each.tokens)
        if tokens is not None:
            out.append({"mark": name, "tokens": tokens})
    if out:
        return out, None
    reasons = [_str(each.reason) for each in found.marks.values()]
    return [], _str(found.reason) or next(filter(None, reasons), None) or thresholds.NO_POINT


def _points(keys: list[tuple[str, str]]) -> dict[tuple[str, str], Any]:
    try:
        return reports.session_points(keys)
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None


def _put_marks(rows: list[dict[str, Any]]) -> None:
    """Sets each row's `marks` and `marks_reason` from its session's own restart point,
    read in one index connection: one read of the files table for every row, and one read
    of the calls of each row with a session id; a row with none has no marks and no
    reason."""
    found = _points([(row["harness"], row["session_id"]) for row in rows
                     if row["session_id"] is not None])
    for row in rows:
        if row["session_id"] is not None:
            row["marks"], row["marks_reason"] = _marks(found.get((row["harness"],
                                                                  row["session_id"])))


def _finds(row: Mapping[str, Any], needle: str, items: Mapping[_Key, Any]) -> bool:
    """Whether the session's typed name, its folder or its project key holds `needle`
    (already casefolded), whatever the case. The folder is the one the row shows, the
    sessions module's when it gives one, and the index's `cwd` too; the key is the
    index's."""
    item = items.get((row["harness"], row["session_id"])) or {}
    name, work_dir = item.get("name"), item.get("folder")
    texts = (row["cwd"], row["project"], name if isinstance(name, str) else None,
             work_dir if isinstance(work_dir, str) else None)
    return any(needle in text.casefold() for text in texts if text)


def _total(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The sums of some sessions' rows, as a report sums its total: the cost of what
    could be priced, null when none of it could; complete when every row is."""
    out: dict[str, Any] = {name: sum(row[name] for row in rows) for name in _SUM_NAMES}
    costs = [row["cost"] for row in rows if row["cost"] is not None]
    out["cost"] = sum(costs) if costs or not out["unpriced_tokens"] else None
    out["complete"] = all(row["complete"] for row in rows)
    paid = [row["harness_cost"] for row in rows if row["harness_cost"] is not None]
    out["harness_cost"] = sum(paid) if paid else None
    out["unknown"] = [] if out["cost"] is not None else ["cost"]
    return out


def sessions(call: Any) -> dict[str, Any]:
    """`GET /api/sessions`: the sessions by cost, the dearest first, or, with `sort`
    (`SESSION_SORTS`), by that value, the most first unless `order` is `asc`; a row with
    no value (an unpriced cost, no context) last either way, and rows of one value by
    session id, then harness, either way. `rows` is `top` of them (200 unless asked, at
    most 500) after the first `skip` (none unless asked); `count` is how many there are
    and `more` how many come after the rows sent. `skip` is a place in the order as the
    index stood at this call, so a pass between two calls can move a row. Each row sent
    carries its session's `context`, its `marks` and what names the session, asked of the
    sessions module for all the rows sent at once; a row with no session id has no
    context and no marks and is named by its folder alone. `marks` are the 1x, 1.5x and
    2x marks of the session's own restart point, worked out live from its main reader's
    calls as `/api/restart-point` works them out, each row's calls read once; with none,
    `marks_reason` says why.

    `q` (2 to 200 characters) keeps the sessions whose typed name, folder or project key
    holds it, whatever the case; the total, the unpriced models and the rules are then
    those of the sessions it keeps, and `filters` names it. It and the `context` sort
    need every session of the range, not only the rows sent, so each reads them once per
    answer: `q` asks the sessions module for every session's name, in chunks of
    `FACTS_MAX`, and the rows sent are named from that answer; the `context` sort reads
    every session's context in one index connection, and the rows sent keep it."""
    top, skip = call.query.get("top"), call.query.get("skip")
    top = TOP_DEFAULT if top is None else top
    skip = 0 if skip is None else skip
    if top < 1:
        raise lb.Refused("top is a number of sessions, 1 or more")
    if skip < 0:
        raise lb.Refused("skip is a number of sessions, 0 or more")
    find = call.query.get("q")
    if find is not None:
        find = find.strip()
        if len(find) < FIND_MIN_CHARS:
            raise lb.Refused(f"find sessions with {FIND_MIN_CHARS} characters or more")
    answer = _read("sessions", call.query)
    rows = [_session_row(row) for row in answer["rows"]]
    named = None
    if find is not None:
        named = _names(_name_keys((row["harness"], row["session_id"]) for row in rows))
        needle = find.casefold()
        rows = [row for row in rows if _finds(row, needle, named[0])]
    sort = call.query.get("sort") or "cost"
    if sort == "context":
        _put_contexts(rows)
    rows = _sorted(rows, sort, call.query.get("order") or "desc")
    sent = rows[skip:skip + top]
    if sort != "context":
        _put_contexts(sent)
    _put_marks(sent)
    ref = _refs(((row["harness"], row["session_id"]) for row in sent), named=named)
    for row in sent:
        row.update(ref(row["harness"], row["session_id"], row["cwd"]))
    out = _report(answer, sent)
    if find is not None:
        out["total"] = _total(rows)
        out["filters"].append({"name": "q", "value": find})
        out["unpriced_models"] = sorted({name for row in rows for name in row["unpriced_models"]})
        out["rules"] = sorted({name for row in rows for name in row["rules"]})
    return {**out, "top": top, "skip": skip, "count": len(rows),
            "more": max(0, len(rows) - skip - len(sent))}


def session(call: Any) -> dict[str, Any]:
    """`GET /api/session?session=ID`: one session by agent and model, over the same
    filters, so it sums to that session's row of `/api/sessions`, and the session's
    `context` and `marks` as that row carries them, whatever the range, and `ref`, what
    names the session. Without `harness`, the context, the marks and the reference are
    those of the one harness holding a session of that id: null, and no marks and no
    reason, when none or two do. `lower_bound` is what sessions says the stored cloud
    copies it counts lack, empty when it counts none."""
    key = (call.query.get("harness"), call.query["session"])
    answer = _read("session", call.query, session=key[1])
    rows = [{"agent": str(row.get("agent")), "kind": str(row.get("kind")),
             "title": _str(row.get("title")), "model": _str(row.get("model")),
             "first_ts": _num(row.get("first_ts")), "last_ts": _num(row.get("last_ts")),
             **_row_sums(row)} for row in answer["rows"]]
    harness = key[0] or (_origins([key]).get(key) or {}).get("harness")
    named = None
    marks: tuple[list[dict[str, Any]], str | None] = ([], None)
    if harness is not None:
        named = _refs([(harness, key[1])], work_dirs=[(harness, key[1])])(harness, key[1])
        marks = _marks(_points([(harness, key[1])]).get((harness, key[1])))
    bound = answer.get("lower_bound") or {}
    return {**_report(answer, rows), "context": _context(_contexts([key]).get(key)),
            "marks": marks[0], "marks_reason": marks[1], "ref": named,
            "lower_bound": _words(bound.get("lacks"))}


def projects(call: Any) -> dict[str, Any]:
    """`GET /api/projects`: tokens and cost by project key, or by `cwd` for none; with
    `by=folder`, by `cwd` alone, so a key an earlier pass stored groups nothing. `home`
    is the account's home folder in both."""
    by = call.query.get("by") or "project"
    answer = _read("projects", call.query, by=by)
    rows = [{"project": _str(row.get("project")), "cwd": _str(row.get("cwd")),
             "models": _words(row.get("models")), **_row_sums(row)}
            for row in answer["rows"]]
    return {**_report(answer, rows), "by": by, "home": _home()}


def _provenance(found: Mapping[str, Any]) -> dict[str, Any]:
    period = found.get("period")
    return {"layer": _str(found.get("layer")), "step": _int(found.get("step")) or 0,
            "rule": str(found.get("rule") or ""), "row": _str(found.get("row")),
            "snapshot": _str(found.get("snapshot")),
            "overridden": _words(found.get("overridden")),
            "period": None if not isinstance(period, Mapping) else {
                "from": _str(period.get("from")), "to": _str(period.get("to"))},
            "note": _str(found.get("note")), "filled": _words(found.get("filled")),
            "variant": _str(found.get("variant"))}


def models(call: Any) -> dict[str, Any]:
    """`GET /api/models`: tokens and cost by model, with where each price came from."""
    answer = _read("models", call.query)
    rows = [{"model": _str(row.get("model")),
             "provenance": [_provenance(found) for found in row.get("provenance") or ()],
             **_row_sums(row)} for row in answer["rows"]]
    return _report(answer, rows)


def cost(call: Any) -> dict[str, Any]:
    """`GET /api/cost`: today and the six days before it, by day and model, in the zone
    the page server shows times in; `today` names the last of them."""
    today = _today()
    since = today - dt.timedelta(days=COST_DAYS - 1)
    answer = _read("daily", {}, since=since.isoformat())
    return {**_report(answer, [_period_row(row) for row in answer["rows"]]),
            "today": today.isoformat()}


# --- the cost terms and the requests -------------------------------------------------------

def _split(found: Any) -> list[dict[str, Any]]:
    return [{"class": str(item.get("class")), "tier": _str(item.get("tier")),
             "tokens": _int(item.get("tokens")) or 0, "cost": _num(item.get("cost")) or 0.0}
            for item in found or ()]


def _term(found: Mapping[str, Any]) -> dict[str, Any]:
    return {"class": str(found.get("class")), "tokens": _int(found.get("tokens")) or 0,
            "price": _num(found.get("price")), "cost": _num(found.get("cost")),
            "price_from": _str(found.get("price_from")), "unknown": _words(found.get("unknown"))}


def _group(found: Mapping[str, Any]) -> dict[str, Any]:
    period = found.get("period")
    return {"model": _str(found.get("model")), "provider": _str(found.get("provider")),
            "tier": _str(found.get("tier")), "above": _int(found.get("above")) or 0,
            "period": None if not isinstance(period, Mapping) else {
                "from": _str(period.get("from")), "to": _str(period.get("to"))},
            "provenance": _provenance(found.get("provenance") or {}),
            "requests": _int(found.get("requests")) or 0,
            "terms": [_term(term) for term in found.get("terms") or ()],
            "cost": _num(found.get("cost")),
            "unpriced_tokens": _int(found.get("unpriced_tokens")) or 0,
            "unknown_rows": _int(found.get("unknown_rows")) or 0,
            "rule": _str(found.get("rule")), "why": _str(found.get("why")),
            "unknown": _words(found.get("unknown"))}


def terms(call: Any) -> dict[str, Any]:
    """`GET /api/terms`: every term of each cost, by model (the default), day, month or,
    with `session`, agent; `session` alone narrows the other keys to that session. The
    total's `saving` is what caching saved over the answer, or null."""
    by = call.query.get("by") or "model"
    given: dict[str, Any] = {"by": by}
    if call.query.get("session"):
        given["session"] = call.query["session"]
    answer = _read("terms", call.query, **given)
    rows = [{"model": _str(row.get("model")), "period": _str(row.get("day", row.get("month"))),
             "agent": _str(row.get("agent")), "kind": _str(row.get("kind")),
             **_row_sums(row), "groups": [_group(group) for group in row.get("groups") or ()],
             "split": _split(row.get("split"))} for row in answer["rows"]]
    total = answer.get("total") or {}
    return {**_report(answer, rows, {**_sums(total), "split": _split(total.get("split")),
                                     "saving": _saving(total.get("saving"))}),
            "by": by}


def _saving(found: Any) -> dict[str, Any] | None:
    """A terms total's `saving` as the route carries it: null unless the report gave
    every figure of it."""
    if not isinstance(found, Mapping):
        return None
    tokens = {name: _int(found.get(name)) for name in ("input_tokens", "read_tokens")}
    dollars = {name: _num(found.get(name))
               for name in ("reads_at_input", "reads_cost", "write_extra", "saved")}
    if None in tokens.values() or None in dollars.values():
        return None
    return {**tokens, **dollars}


def _mark(found: Mapping[str, Any]) -> dict[str, Any]:
    return {"after": _int(found.get("after")) or 0, "ts": _num(found.get("ts")),
            "trigger": _str(found.get("trigger")), "pre_tokens": _int(found.get("pre_tokens"))}


_REQUEST_CLASSES = ("fresh_input", "cache_read", "cache_write_5m", "cache_write_1h", "output")


def _request_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"n": _int(row.get("n")) or 0, "ts": _num(row.get("ts")),
            "model": _str(row.get("model")), "tier": _str(row.get("tier")),
            "turn": _int(row.get("turn")), "turn_start": bool(row.get("turn_start")),
            "context": _int(row.get("context")), "window": _int(row.get("window")),
            **{name: _int(row.get(name)) or 0 for name in _REQUEST_CLASSES},
            "unknown": _words(row.get("unknown")), "synthetic": bool(row.get("synthetic")),
            "cost": _num(row.get("cost")),
            "split": [{"class": str(item.get("class")), "cost": _num(item.get("cost"))}
                      for item in row.get("split") or ()]}


def requests(call: Any) -> dict[str, Any]:
    """`GET /api/requests?session=ID&agent=ID`: one row per request of one session's
    agent (`main` unless `agent` names another), with its compactions placed between
    the rows and what the report can't show."""
    answer = _read("requests", call.query, session=call.query["session"],
                   agent=call.query.get("agent") or "main")
    total = answer.get("total") or {}
    cut = {**_sums(total), "marks": [_mark(mark) for mark in total.get("marks") or ()],
           "turns": _int(total.get("turns")),
           "claimed_elsewhere": _int(total.get("claimed_elsewhere")) or 0,
           "copied_marks": _int(total.get("copied_marks")) or 0,
           "marks_known": bool(total.get("marks_known"))}
    return _report(answer, [_request_row(row) for row in answer["rows"]], cut)


# --- the rates -----------------------------------------------------------------------------

#: The most model ids `/api/prices?models=` takes, and the most matches `?q=` sends.
PRICES_MAX = 100
MATCHES_MAX = 50
_PRICES = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")


def _prices_of(found: Mapping[str, Any]) -> dict[str, Any]:
    return {name: _num(found.get(name)) for name in _PRICES}


def _conditions(found: Mapping[str, Any]) -> dict[str, Any]:
    return {"above_tokens": _int(found.get("above_tokens")),
            "service_tier": _str(found.get("service_tier")), "speed": _str(found.get("speed"))}


def _tiers(facts: Any, defaults: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Each tier of `facts` with its conditions and the prices a request under it pays,
    as `moxi_usage.cost.prices` works them out, and which of those came from the tier's
    input price or the model's own row."""
    import dataclasses

    from . import cost

    tiers = facts.tiers if isinstance(facts.tiers, Mapping) else {}
    out = []
    for name in sorted(tiers):
        tier = tiers[name]
        if not isinstance(tier, Mapping):
            continue
        paid = cost.prices(dataclasses.replace(facts, tiers={name: tier}), defaults,
                           size=_int(tier.get("above_tokens")) or 0,
                           service_tier=_str(tier.get("service_tier")),
                           speed=_str(tier.get("speed")))
        out.append({"name": str(name), "conditions": _conditions(tier),
                    "prices": {field: _num(getattr(paid, field)) for field in _PRICES},
                    "from_tier_input": list(paid.from_tier_input),
                    "from_row": list(paid.from_row)})
    return out


def _rate(facts: Any, table: Any, asked: str | None) -> dict[str, Any]:
    data = facts.as_dict()
    defaults = table.defaults.get(facts.provider) if isinstance(facts.provider, str) else None
    window, most = data.get("window"), data.get("max_output")
    return {"model": _str(facts.model), "asked_provider": asked,
            **_prices_of(data), "window": _int(window), "max_output": _int(most),
            "provider": _str(data.get("provider")), "tiers": _tiers(facts, defaults),
            "provenance": _provenance(data.get("provenance") or {}),
            "unknown": _words(data.get("unknown"))}


def _override(row: Mapping[str, Any]) -> dict[str, Any]:
    tiers = row.get("tiers") if isinstance(row.get("tiers"), Mapping) else {}
    return {"id": str(row.get("id")), "match": str(row.get("match") or "exact"),
            "prices": _prices_of(row), "window": _int(row.get("window")),
            "max_output": _int(row.get("max_output")),
            "tiers": [{"name": str(name), "conditions": _conditions(tier),
                       "prices": _prices_of(tier)} for name, tier in tiers.items()],
            "provider": _str(row.get("provider")), "from": _str(row.get("from")),
            "to": _str(row.get("to")), "note": _str(row.get("note"))}


def _ids(text: str | None) -> list[str]:
    return [] if text is None else [part.strip() for part in text.split(",")]


def prices(call: Any) -> dict[str, Any]:
    """`GET /api/prices`: the model table's rates, read with no pass and no SQL. Always
    its effective date, layers, `[[model]]` rows and problems; with `models=ID,...` (up
    to `PRICES_MAX`, each looked up now under the provider at the same place of
    `providers=`, none when that place is empty) those models' facts; with `q=TEXT` the
    table's ids that hold it, ignoring case, the first `MATCHES_MAX` by id, and how many
    matched."""
    query = call.query
    asked, text, given = query.get("models"), query.get("q"), query.get("providers")
    if asked is not None and text is not None:
        raise lb.Refused("ask for models or search with q, not both")
    if given is not None and asked is None:
        raise lb.Refused("providers go with models, one for each id")
    from . import models as tables

    try:
        table = tables.table()
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    found: list[dict[str, Any]] = []
    matched = 0
    if asked is not None:
        ids = _ids(asked)
        if len(ids) > PRICES_MAX:
            raise lb.Refused(f"ask for at most {PRICES_MAX} models at once, not {len(ids)}")
        providers = _ids(given) if given is not None else [""] * len(ids)
        if len(providers) != len(ids):
            raise lb.Refused(f"{len(providers)} providers for {len(ids)} models: give one "
                             "for each id, empty for none")
        for model, provider in zip(ids, providers, strict=True):
            if model:
                found.append(_rate(table.lookup(model, provider=provider or None), table,
                                   provider or None))
    elif text is not None:
        if len(text.strip()) < 2:
            raise lb.Refused("search with 2 characters or more")
        needle = text.strip().casefold()
        hits = [model for model in table.ids() if needle in model.casefold()]
        matched = len(hits)
        found = [_rate(table.lookup(model), table, None) for model in hits[:MATCHES_MAX]]
    summary = tables.summary(table)
    overrides = next((layer.get("overrides") or [] for layer in summary["layers"]
                      if layer["layer"] == "override"), [])
    return {"effective_date": _str(summary.get("effective_date")),
            "rows": _int(summary.get("rows")) or 0,
            "layers": [{"layer": str(layer["layer"]), "date": _str(layer.get("date")),
                        "rows": _int(layer.get("rows")) or 0} for layer in summary["layers"]],
            "overrides": [_override(row) for row in overrides],
            "problems": _words(summary.get("problems")),
            "models": found, "matched": matched}


# --- the index -----------------------------------------------------------------------------

_LANE_COUNTS = ("files", "excluded", "held", "requests", "duplicates")


def _lane(row: Mapping[str, Any]) -> dict[str, Any]:
    unreadable = [{"path": str(pair[0]), "reason": str(pair[1])}
                  for pair in row.get("unreadable") or ()
                  if isinstance(pair, (list, tuple)) and len(pair) == 2]
    out = {"lane": str(row.get("lane")), "harness": _str(row.get("harness")),
           "state": _str(row.get("state")), "reason": _str(row.get("reason")),
           "root": _str(row.get("root")), "listed": _int(row.get("listed")),
           "compressed": _int(row.get("compressed")),
           "other_root": _int(row.get("other_root")),
           "checked_at": _num(row.get("checked_at")), "unreadable": unreadable,
           "imports_path": _str(row.get("imports_path")),
           "imports_reason": _str(row.get("imports_reason")),
           "imported": _int(row.get("imported")),
           "originator_only": _int(row.get("originator_only")),
           "held_reasons": _named(row.get("held_reasons") or {}, lambda n: _int(n) or 0)}
    out.update({name: _int(row.get(name)) or 0 for name in _LANE_COUNTS})
    return out


def _file(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"lane": str(row.get("lane")), "path": str(row.get("path")),
            "part": str(row.get("part") or "")}


def _status(answer: Mapping[str, Any]) -> dict[str, Any]:
    total = answer.get("total") or {}
    cut = {name: _int(total.get(name)) or 0
           for name in (*_LANE_COUNTS, "lanes", "duplicate_files", "index_version")}
    cut["held_rows"] = [{**_file(row), "reason": str(row.get("reason"))}
                        for row in total.get("held_rows") or ()]
    cut["duplicate_rows"] = [
        {**_file(row), "session_id": _str(row.get("session_id")),
         "requests": _int(row.get("requests")) or 0, "of_lane": str(row.get("of_lane")),
         "of_path": str(row.get("of_path")), "of_part": str(row.get("of_part") or "")}
        for row in total.get("duplicate_rows") or ()]
    cut["last_pass"] = _num(total.get("last_pass"))
    return {"today": _today().isoformat(),
            "lanes": [_lane(row) for row in answer.get("rows") or ()], "total": cut,
            "index": _index(answer.get("index") or {})}


def _status_now() -> dict[str, Any]:
    try:
        return api.report("status", fresh=False).as_dict()
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None


def status(call: Any) -> dict[str, Any]:
    """`GET /api/status`: the index's lanes, held rows, last pass and note."""
    from moxi.harnesses import display_name

    return {**_status(_status_now()),
            "harness_names": {name: display_name(name) for name in HARNESSES}}


# --- skill loads ---------------------------------------------------------------------------

def _skills_now(tz: str | None) -> dict[str, Any]:
    try:
        found = api.report("skills", fresh=False, tz=tz)
    except api.ReportError:
        raise lb.BadRequest("tz", "not a time zone this system knows") from None
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    return reports.skills_answer(found)


def _skill_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"harness": str(row.get("harness")), "name": _str(row.get("name")),
            "dir": _str(row.get("dir")), "via": str(row.get("via")),
            "counts": [_int(n) or 0 for n in row.get("counts") or ()],
            "loads": _int(row.get("loads")) or 0, "last_at": _num(row.get("last_at")),
            "in": [_int(n) or 0 for n in row.get("in") or ()]}


def _missing(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"code": str(row.get("code")), "harness": _str(row.get("harness")),
            "count": _int(row.get("count")), "date": _str(row.get("date")),
            "note": _str(row.get("note")), "name": _str(row.get("name")),
            "dir": _str(row.get("dir"))}


async def skill_loads(call: Any) -> dict[str, Any]:
    """`GET /api/skill-loads`: each skill's loads in the last 30 days, cut in `tz` (the
    shown zone when none is given), from the index as it is, with `running`. A zone this
    system doesn't know is a 400."""
    running = _feed().running()
    answer = await aio.offload(_skills_now, call.query.get("tz") or None)
    return {"tz": str(answer["tz"]), "days": _words(answer["days"]),
            "rows": [_skill_row(row) for row in answer["rows"]],
            "sessions": [{"harness": str(item.get("harness")),
                          "session": str(item.get("session"))}
                         for item in answer["sessions"]],
            "harnesses": _words(answer["harnesses"]),
            "complete": bool(answer["complete"]),
            "missing": [_missing(item) for item in answer["missing"]],
            "last_pass": _num(answer["last_pass"]), "running": running}


# --- limits --------------------------------------------------------------------------------

_WINDOW_KEYS = frozenset(WINDOW.items)


def _window(row: Mapping[str, Any]) -> dict[str, Any]:
    extra = row.get("extra")
    return {
        "harness": str(row.get("harness")),
        "usage_account_id": _str(row.get("usage_account_id")),
        "usage_account_name": _str(row.get("usage_account_name")),
        "signin_state": _str(row.get("signin_state")),
        "limit_id": str(row.get("limit_id")), "window_minutes": _int(row.get("window_minutes")), "label": str(row.get("label")),
        "state": str(row.get("state")), "reason": _str(row.get("reason")),
        "slot": _str(row.get("slot")), "used_percent": _num(row.get("used_percent")),
        "resets_at": _str(row.get("resets_at")), "observed_at": _str(row.get("observed_at")),
        "seen_at": _str(row.get("seen_at")),
        "source": _str(row.get("source")), "session_id": _str(row.get("session_id")),
        "plan_type": _str(row.get("plan_type")), "full_at": _str(row.get("full_at")),
        "projection": _str(row.get("projection")), "fit": _int(row.get("fit")) or 0,
        "opened": _str(row.get("opened")), "note": _str(row.get("note")),
        "dollars": [{"name": name, "value": value} for name, value
                    in dollars(extra if isinstance(extra, Mapping) else {})],
        "unknown": [name for name in _words(row.get("unknown")) if name in _WINDOW_KEYS],
        "unscheduled_reset": _early(row.get("unscheduled_reset")),
    }


def _early(reset: Any) -> dict[str, Any] | None:
    if not isinstance(reset, Mapping):
        return None
    return {"observed_at": str(reset.get("observed_at")),
            "used_percent": float(reset.get("used_percent") or 0),
            "before_observed_at": str(reset.get("before_observed_at")),
            "before_percent": float(reset.get("before_percent") or 0),
            "scheduled_reset_at": str(reset.get("scheduled_reset_at"))}


def _limits_value(answer: Mapping[str, Any]) -> dict[str, Any]:
    pull = answer.get("pull")
    return {
        "today": _today().isoformat(),
        "rows": [_window(row) for row in answer.get("rows") or ()],
        "pull": None if not isinstance(pull, Mapping) else {
            "tried": bool(pull.get("tried")), "ok": bool(pull.get("ok")),
            "reason": _str(pull.get("reason")), "via": _str(pull.get("via")),
            "added": _int(pull.get("added")) or 0},
        "notes": _words(answer.get("notes")),
    }


def _limits(*, pull: bool) -> tuple[float, dict[str, Any]]:
    try:
        found = api.limits(pull=pull)
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    return float(found.now), _limits_value(found.as_dict())


def gather_limits() -> dict[str, Any]:
    """The `limits` topic's value, `/api/limits`'s without `now`, gathered with a Codex
    pull through turns when the newest Codex reading is older than
    `limits.codex_pull_after_s`."""
    return _limits(pull=True)[1]


def limits(call: Any) -> dict[str, Any]:
    """`GET /api/limits`: each plan window now, from the readings stored. It makes no
    Codex pull, so it does not wait on turns: the poller pulls, and the `limits` topic
    carries what a pull brought."""
    now, value = _limits(pull=False)
    return {"now": now, **value}


#: Home's row names a main window by its duration, never by its label.
_SUMMARY_WINDOWS = {plan.FIVE_HOUR: "5h", plan.SEVEN_DAY: "7d"}


def _taken(row: Mapping[str, Any]) -> bool:
    """Whether a limits row is one Home's row says: a `fresh` 5-hour or 7-day window of
    its harness's main limit, with its percent, reset and reading time."""
    return (row["state"] == plan.FRESH
            and row["limit_id"] == plan.MAIN_LIMIT.get(row["harness"])
            and row["window_minutes"] in _SUMMARY_WINDOWS
            and row["used_percent"] is not None and row["resets_at"] is not None
            and row["observed_at"] is not None)


def _moment(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text)


def _reported(row: Mapping[str, Any]) -> str:
    """When the row's figures were last reported: `seen_at`, else the first read."""
    seen = row.get("seen_at")
    if isinstance(seen, str) and seen:
        return seen
    return row["observed_at"]


def _summary_plans(rows: Iterable[Mapping[str, Any]]) -> tuple[dict[str, Any] | None,
                                                                 list[dict[str, Any]]]:
    """Each harness's main windows, and the harness whose taken rows were reported last.

    A plan is one harness's taken rows: `observed_at` is when its newest window's figures
    were first read, `seen_at` when they were last reported. The plans come in the order
    the limits list harnesses, any other after them by name. The first of the pair is the
    plan reported last, None when no harness has a taken row.
    """
    by: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        if _taken(row):
            by.setdefault(row["harness"], []).append(row)
    if not by:
        return None, []
    newest = {harness: max(found, key=lambda row: _moment(_reported(row)))
              for harness, found in by.items()}
    known = list(LIMIT_HARNESSES)

    def plan_of(harness: str) -> dict[str, Any]:
        winner = newest[harness]
        found = sorted(by[harness], key=lambda row: row["window_minutes"])
        return {"harness": harness, "observed_at": winner["observed_at"],
                "seen_at": _reported(winner),
                "windows": [{"window": _SUMMARY_WINDOWS[row["window_minutes"]],
                             "used_percent": row["used_percent"],
                             "resets_at": row["resets_at"], "full_at": row["full_at"],
                             "opened": row["opened"]}
                            for row in found]}

    last = max(newest, key=lambda name: _moment(_reported(newest[name])))
    order = sorted(by, key=lambda name: (known.index(name) if name in known else len(known),
                                         name))
    return plan_of(last), [plan_of(harness) for harness in order]


def _summary_cost() -> dict[str, Any] | None:
    """Today's cost over every model, as the cost block sums it; None when the index
    holds no request today, when there is no index, and when the report is refused."""
    today = _today().isoformat()
    try:
        answer = _read("daily", {}, since=today, until=today)
    except lb.Refused:
        return None
    rows = [row for row in answer["rows"] if row.get("day") == today]
    if not rows:
        return None
    return {"day": today, "dollars": sum(_num(row.get("cost")) or 0.0 for row in rows),
            "complete": all(bool(row.get("complete", True)) for row in rows)}


def summary(call: Any) -> dict[str, Any]:
    """`GET /api/summary`: Home's Usage row, the one read the gateway reaches. It never
    pulls: a route the phone polls must not start Codex, so it says what the readings
    store and the newest rollout hold, with when they were read."""
    now, value = _limits(pull=False)
    last, plans = _summary_plans(value["rows"])
    return {"now": now, "limits": last, "plans": plans, "cost": _summary_cost()}


def _reading(found: Any) -> dict[str, Any]:
    return {"at": plan.iso(found.observed_at), "used_percent": _num(found.used_percent)}


def _used(harness: str, since: float) -> dict[str, Any] | None:
    """The sessions of `harness` with requests from `since` on, from the index as it is:
    how many, their requests and cost from then, and the `USED_MAX` dearest, as the
    sessions report's rows, not yet named. None when there is no index at this version
    to read."""
    try:
        if not reports.readable():
            return None
        answer = api.report("sessions", fresh=False, since=since, harness=harness).as_dict()
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    rows = sorted((_session_row(row) for row in answer["rows"]), key=_by_cost)
    total = _sums(answer.get("total") or {})
    return {"since": plan.iso(since), "count": len(rows), "requests": total["requests"],
            "cost": total["cost"], "complete": total["complete"],
            "rows": rows[:USED_MAX]}


def window(call: Any) -> dict[str, Any]:
    """`GET /api/window?harness=&limit_id=&minutes=`: one plan window opened. Its row is
    picked as `/api/limits` picks it, from the readings store as it is: the store is
    opened only when it exists, and nothing is created, pruned or pulled. A window with
    no `fresh` row is refused (422), so the answer is the reading its limits row shows.
    `opened` is the row's; `readings` counts the period's readings, with the row's own
    as `last` and the earliest as `first`, null when it is the same one; `last.session`
    is what names the session the reading came from, null when it names none; `used` is
    the sessions of the harness since the window opened, for the harness's main limit
    with a known `opened`, else null. The sessions module is asked once, for the
    reading's session and the sessions listed."""
    harness, limit_id, minutes = _window_asked(call)
    try:
        found = plan.window(harness, limit_id, minutes)
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    if found is None or found.row.state != plan.FRESH:
        raise lb.Refused("there is no fresh reading of this window")
    row = found.row
    main = limit_id == plan.MAIN_LIMIT[harness]
    used = _used(harness, row.opened) if main and row.opened is not None else None
    read_by = _str(found.last.session_id) or None
    spent = [] if used is None else used["rows"]
    last = [] if read_by is None else [(harness, read_by)]
    ref = _refs([*last, *((item["harness"], item["session_id"]) for item in spent)],
                work_dirs=last)
    if used is not None:
        used["rows"] = [{**ref(item["harness"], item["session_id"], item["cwd"]),
                         "requests": item["requests"], "cost": item["cost"]}
                        for item in spent]
    return {
        "now": found.now, "today": _today().isoformat(), "harness": harness,
        "limit_id": limit_id, "window_minutes": minutes,
        "resets_at": plan.iso(row.resets_at), "used_percent": float(row.used_percent),
        "opened": plan.iso(row.opened),
        "readings": {"count": found.count,
                     "first": None if found.first is None else _reading(found.first),
                     "last": {**_reading(found.last),
                              "session": None if read_by is None
                              else ref(harness, read_by)}},
        "used": used,
    }


def _window_asked(call: Any) -> tuple[str, str, int]:
    """The window a route names: `harness`, `limit_id` and `minutes`, refused unless
    `minutes` is 1 or more."""
    minutes = call.query["minutes"]
    if minutes < 1:
        raise lb.Refused("minutes is a window's duration, 1 or more")
    return call.query["harness"], call.query["limit_id"], minutes


def readings(call: Any) -> dict[str, Any]:
    """`GET /api/readings?harness=&limit_id=&minutes=`: one window's current period, its
    readings and paces, as `api.readings` answers it. The window is picked as
    `/api/window` picks it, and one with no `fresh` row is refused (422) as there."""
    try:
        found = api.readings(*_window_asked(call))
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    if found is None:
        raise lb.Refused("there is no fresh reading of this window")
    return found.as_dict()


def per_percent(call: Any) -> dict[str, Any]:
    """`GET /api/per-percent?harness=&limit_id=&minutes=`: what a point of one window
    cost on this machine, as `api.per_percent` answers it, refused (422) as
    `/api/readings` is."""
    try:
        found = api.per_percent(*_window_asked(call))
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    if found is None:
        raise lb.Refused("there is no fresh reading of this window")
    return found.as_dict()


def periods(call: Any) -> dict[str, Any]:
    """`GET /api/periods?harness=&limit_id=&minutes=&count=`: the last `count` periods of
    one window (13 unless asked, 1 to 53), as `api.periods` answers them. Refused (422)
    as `/api/readings` is, and for a window whose start is unknown."""
    count = call.query.get("count")
    count = 13 if count is None else count
    if count < 1:
        raise lb.Refused("count is a number of periods, 1 or more")
    try:
        found = api.periods(*_window_asked(call), count=count)
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    if found is None:
        raise lb.Refused("there is no fresh reading of this window, or when it opened is "
                         "unknown")
    return found.as_dict()


# --- the restart point -----------------------------------------------------------------------

def restart_point(call: Any) -> dict[str, Any]:
    """`GET /api/restart-point?harness=&session=[&agent=]`: one reader's restart point,
    worked out live (`moxi_usage.thresholds.point`) from its own calls as the index holds
    them (`reports.reader_calls`): the session's main reader, or its agent `agent` (an
    agent id the session answer gives; `main` or none is the main reader). `model` is
    the reader's newest named model as it is priced, null when none is known; `marks`
    lists the 1x, 1.5x and 2x marks, each `{mark, tokens, reason}` with exactly one of
    `tokens` and `reason` null;
    `reason` says why there is no restart point (no index, no such reader, or the
    calls or the model table give none), else null. It reads the index and the model
    table and writes nothing."""
    from . import thresholds

    harness, session_id = call.query["harness"], call.query["session"]
    agent = call.query.get("agent") or "main"
    try:
        calls = reports.reader_calls(harness, session_id, agent=agent)
        found = None if calls is None else thresholds.point(thresholds.fold(calls))
    except _OWN_WORDS as exc:
        raise lb.Refused(str(exc)) from None
    if found is None:
        reason: str | None = NO_READER
        model, marks = None, {}
    else:
        reason, model, marks = found.reason, found.model, found.marks
    out = []
    for name in thresholds.MARKS:
        each = marks.get(name)
        tokens = None if each is None else _int(each.tokens)
        why = (None if tokens is not None
               else _str(getattr(each, "reason", None)) or reason or "no restart point")
        out.append({"mark": name, "tokens": tokens, "reason": why})
    return {"harness": harness, "session": session_id, "model": _str(model),
            "marks": out, "reason": _str(reason)}


#: Why `/api/restart-point` has no point for a reader the index does not hold.
NO_READER = "the index holds no requests of this session"


# --- the pass, the topics and the poller ---------------------------------------------------

class _Feed:
    """The topics, the limits Snapshot and poller, and the pass, on one event loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.topics = lb.Topics(*TOPICS)
        self.snapshot = lb.Snapshot(gather_limits, self.topics, "limits")
        self.poller: asyncio.Task[None] | None = None
        self.pass_task: asyncio.Task[None] | None = None

    # The poller.

    def start_poller(self) -> None:
        if self.poller is None:
            self.poller = self.loop.create_task(self._poll(), name="usage limits poller")

    async def _poll(self) -> None:
        while True:
            try:
                await self.snapshot.on_changed()
            except Exception as exc:
                _log_once(exc, "the limits poller's gather failed")
            await asyncio.sleep(PERIOD)

    # The pass.

    def running(self) -> bool:
        return self.pass_task is not None and not self.pass_task.done()

    def publish_index(self, *, running: bool, last_pass: float | None,
                      note: str | None) -> None:
        self.topics.publish("index", {"running": running, "last_pass": last_pass,
                                      "note": note})

    def start(self, hold: contextlib.ExitStack, last_pass: float | None) -> None:
        self.publish_index(running=True, last_pass=last_pass, note=None)
        self.pass_task = self.loop.create_task(self._pass(hold, last_pass),
                                               name="usage index pass")

    async def _pass(self, hold: contextlib.ExitStack, last_pass: float | None) -> None:
        with hold:
            try:
                answer = await aio.offload(_fresh_status)
            except _OWN_WORDS as exc:
                note = str(exc)
            except Exception as pass_exc:
                _log_once(pass_exc, "the page's pass failed")
                note = (f"the pass failed ({type(pass_exc).__name__}); the page server's log "
                        "has the details")
            else:
                found = _index(answer.get("index") or {})
                last_pass, note = found["last_pass"], found["note"]
            self.publish_index(running=False, last_pass=last_pass, note=note)


def _fresh_status() -> dict[str, Any]:
    return api.report("status", fresh=True).as_dict()


_current: _Feed | None = None


def _feed() -> _Feed:
    # A page server runs one loop for its life; a loop of its own per in-process test
    # gets a fresh feed, since a task and its Snapshot belong to one loop.
    global _current
    loop = asyncio.get_running_loop()
    if _current is None or _current.loop is not loop:
        _current = _Feed(loop)
    return _current


async def start_pass(call: Any) -> dict[str, Any]:
    """`POST /api/pass`: start a pass unless one this server started still runs, and
    answer at once. Refused (422) with no index or one at another version."""
    feed = _feed()
    if feed.running():
        return {"started": False, "running": True}
    answer = await aio.offload(_status_now)
    total, found = answer.get("total") or {}, answer.get("index") or {}
    if total.get("index_version") != store.INDEX_VERSION:
        raise lb.Refused(found.get("note") or "run `moxi usage index` to build the index")
    if feed.running():                            # another call started one meanwhile
        return {"started": False, "running": True}
    hold = contextlib.ExitStack()
    hold.enter_context(call.busy("pass"))
    feed.start(hold, _num(total.get("last_pass")))
    return {"started": True, "running": True}


PRICE_LABELS = {"input": "Input", "cache_read": "Cache read",
                "cache_write_5m": "Cache write, 5 min", "cache_write_1h": "Cache write, 1 h",
                "output": "Output"}
PRICE_ORDER = ("input", "cache_read", "cache_write_5m", "cache_write_1h", "output")
EVERY_BOX = "Every box needs a number. Use 0 for a class the model never bills."


def _price(name: str, text: str) -> float:
    """A form price as a finite number of 0 or more, or a readable refusal."""
    try:
        value = float(text.strip())
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value < 0:
        raise lb.Refused(f"{PRICE_LABELS[name]} must be a number of 0 or more")
    return value


def _write_model_price(body: Mapping[str, Any]) -> dict[str, Any]:
    """Check and write one model row against one version of usage's config."""
    model = body["id"].strip()
    if not model:
        raise lb.Refused("the model id cannot be empty")
    if any(name not in body or not isinstance(body[name], str) or not body[name].strip()
           for name in PRICE_ORDER):
        raise lb.Refused(EVERY_BOX)
    row = {"id": model,
           **{name: _price(name, body[name]) for name in settings.PRICE_FIELDS}}
    try:
        source, source_stamp = moxi.config.draft_text(settings.MODULE, [])
        current = moxi.config.check_text(settings.MODULE, settings.schema(), source)
        rows = [dict(item) for item in current[settings.KEY]]
        # The row lookup reaches first for the model now: its exact rows in effect, a
        # dated one before an undated one. Replacing that row's prices keeps its other
        # fields and its period; with no such row, the save adds an undated one.
        now = time.time()
        reached = sorted((over for over in settings.overrides(current)
                          if over.match == "exact" and over.id.strip() == model
                          and over.covers(now)),
                         key=lambda over: (not over.dated, over.number))
        if reached:
            index = reached[0].number - 1
            rows[index] = {**rows[index], **row}
        else:
            rows.append(row)
        _, stamp = moxi.config.draft_text(
            settings.MODULE, [(settings.KEY, rows)], base=source_stamp)
        moxi.config.set_many(settings.MODULE, [(settings.KEY, rows)], by="ui", base=stamp)
    except moxi.config.ConfigChanged:
        raise lb.Conflict("the config changed; try again") from None
    except moxi.config.ConfigError as exc:
        raise lb.Refused(str(exc)) from None
    return {"model": model, "saved": True}


async def model_price(call: Any) -> dict[str, Any]:
    """`POST /api/model-price`: add one model's prices to usage's config."""
    return await aio.offload(_write_model_price, call.body)


async def events(call: Any) -> Any:
    """`GET /api/events`: the stream over `limits` and `index`. The first call starts
    the limits poller, which then runs for the page server's life."""
    feed = _feed()
    feed.start_poller()
    return call.stream(feed.topics)


__all__ = ["COST_DAYS", "FACTS_MAX", "MATCHES_MAX", "PERIOD", "PRICES_MAX", "TOPICS", "cost",
           "daily", "events", "gather_limits", "limits", "models", "per_percent", "periods",
           "model_price", "prices", "projects", "readings", "requests", "restart_point", "session", "sessions",
           "start_pass", "status", "terms", "window"]
