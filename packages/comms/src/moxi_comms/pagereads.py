"""The page's reads of comms' record and books, in the page server's process.

These reads ask the daemon nothing, so they answer with it down. Each opens comms.db
read-only when its handler starts and closes it before it answers; nothing is held
between reads:

- **The books and the directory** on one `store.open_read` connection with its schema
  step checked: no lock, no gate, no move of comms 0.2's files, no migration, and every
  write refused.
- **The record** through `open_record(read_only=True)`, which opens the local record the
  same way and the mock record's file as the CLI does.

Which store answers what:

- no `comms.db`, or no `#names` room in it: `up`, with no message, and no file made;
- comms 0.2's files waiting to be moved (`store.Unmoved`), a schema at another step than
  this comms knows (`store.StepMismatch`), a store that can't be opened or read, or any
  other failure: `error`, with a fixed sentence naming only the exception's class. Each
  class is logged once with its text and traceback; no exception's text reaches the
  browser.

A query value the page never sends (an id that is not a message id, a day that is not a
date, a limit under one, an empty address) answers `error` with a fixed sentence, and
opens nothing. A message id is all digits, at most `MESSAGE_ID_MAX`, SQLite's largest
integer.

A message is listed only when its line zero is a machine line: a prose message, which
no list shows, is left out and not counted. Its rows come from one query of the books'
`queue` and one of `dropped` for every message an answer carries, and its author from
`attribution.from_record`, run only on the messages the answer carries. A read that
weighs every message of a window (`/api/mail-state`) names an agent's or a module's
post by its `author_id`, with no directory query (`authored`); so does a thread's read,
which weighs every message of the record (`/api/thread`), and a refresh of a thread
reads only the messages above the newest one the page holds.

`/api/mail-state` decides whether an ask was answered by `replies`, the rule the
daemon's `awaiting` uses, applied over the record: with the operator as the answerer for
the asks to the operator (`owed`), and with each awaited agent for the asks between agents.

Like `page`, this module is imported only by the page server and loopback's export.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from . import attribution, constants, directory, kept_asks, machine_line, replies, spans, words
from .owed import epoch_of
from .paths import comms_db
from .provision import NAMES
from .record import (AUTHOR_IDENTITY, AUTHOR_OPERATOR, AUTHOR_OPERATOR_OLD, AUTHOR_RESERVED,
                     open_record)
from .replies import SentEntry
from .scoping import (GLOBAL, OPERATOR_NAME, identity_of, qualify, split_tag, tag_matches,
                      tag_matches_address)
from .store import open_read

#: `/api/messages`' `limit` when the query names none.
LIMIT = 12
#: How many messages each step back reads when an earlier day is read whole.
DAY_PAGE = 200
#: How many of one address's rows `/api/queue` sends.
QUEUE_CAP = 50
#: `/api/thread`'s `limit` when the query names none.
THREAD_LIMIT = 6
#: How many messages each step back reads when a thread is read from the record.
THREAD_PAGE = 500

#: The record's one time spelling, UTC.
STAMP = "%Y-%m-%dT%H:%M:%SZ"

#: What the page shows for a read that failed, naming only the exception's class.
READ_ERROR = ("comms' page server couldn't read comms' record and books ({}); its log "
              "has the details")
#: What the page shows for a query value it never sends.
BAD_QUERY = "the read's query holds a value this page never sends"
#: What the page shows for an earlier day asked for with no message id to read back from.
NO_CURSOR = "a day before today is read back from a message id, and none was given"

#: The largest message id: SQLite's largest integer.
MESSAGE_ID_MAX = 2**63 - 1

_ID = re.compile(r"\A[0-9]{1,19}\Z")
_DAY = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")

log = logging.getLogger("moxi.comms.page")

_logged: set[type] = set()
_logged_lock = threading.Lock()


class _Refused(ValueError):
    """A query the handler refuses; its one argument is the detail the page shows."""


def _log_once(err: BaseException, what: str) -> None:
    with _logged_lock:
        first = type(err) not in _logged
        _logged.add(type(err))
    if first:
        log.error("%s (%s)", what, type(err).__name__, exc_info=err)


def _today() -> dt.date:
    """Today in the shown zone."""
    from moxi import times

    return dt.date.fromisoformat(times.day(time.time()))


# --- opening -----------------------------------------------------------------------------


@dataclass
class Store:
    """One read's open store: the books' and directory's connection, the record and
    the `#names` room."""

    conn: sqlite3.Connection
    record: Any
    room: str


@contextlib.contextmanager
def books() -> Iterator[sqlite3.Connection | None]:
    """comms.db's connection, opened read-only with its step checked for one read, rows
    as `sqlite3.Row`, or None when there is no `comms.db`. It is closed when the block
    ends."""
    target = comms_db()
    try:
        conn = open_read(target, check_step=True)
    except sqlite3.OperationalError:
        if not target.exists():
            yield None
            return
        raise
    try:
        # As the directory's own connections answer, so its reads and attribution's
        # take this one.
        conn.row_factory = sqlite3.Row
        yield conn
    finally:
        conn.close()


@contextlib.contextmanager
def opened() -> Iterator[Store | None]:
    """The store, opened read-only for one read, or None when there is no `comms.db` or
    no `#names` room in it. Both connections are closed when the block ends."""
    with books() as conn:
        if conn is None:
            yield None
            return
        found = directory.room_by_name(conn, NAMES)
        if found is None:
            yield None
            return
        record = open_record(read_only=True)
        try:
            yield Store(conn=conn, record=record, room=str(found["room_id"]))
        finally:
            record.close()


def answer(empty: dict[str, Any], read) -> dict[str, Any]:
    """`read()`'s keys with `state` `up`; `empty`'s keys with `state` `error` and a fixed
    `detail` when `read` refuses its query (`_Refused`) or fails."""
    try:
        return {"state": "up", "detail": None, **read()}
    except _Refused as exc:
        return {"state": "error", "detail": exc.args[0], **empty}
    except Exception as exc:
        _log_once(exc, "reading comms' record and books failed")
        return {"state": "error", "detail": READ_ERROR.format(type(exc).__name__),
                **empty}


# --- query values ------------------------------------------------------------------------


def is_message_id(raw: str) -> bool:
    """`raw` is a message id: all digits, at most `MESSAGE_ID_MAX`."""
    return bool(_ID.match(raw)) and int(raw) <= MESSAGE_ID_MAX


def query_id(raw: str | None) -> str | None:
    """A query's message id: a string of digits, or None when it is absent."""
    if raw is None:
        return None
    if not is_message_id(raw):
        raise _Refused(BAD_QUERY)
    return raw


def _day(raw: str | None, today: dt.date) -> dt.date:
    if raw is None:
        return today
    if not _DAY.match(raw):
        raise _Refused(BAD_QUERY)
    try:
        return dt.date.fromisoformat(raw)
    except ValueError:
        raise _Refused(BAD_QUERY) from None


def _address(raw: str | None) -> str:
    """A query's address: any string but the empty one, which the page never sends."""
    if not raw:
        raise _Refused(BAD_QUERY)
    return raw


def _limit(raw: int | None, default: int) -> int:
    if raw is None:
        return default
    if raw < 1:
        raise _Refused(BAD_QUERY)
    return raw


# --- times -------------------------------------------------------------------------------


def stamp(epoch: float) -> str:
    """Epoch seconds in the record's time spelling."""
    return time.strftime(STAMP, time.gmtime(epoch))  # noqa: MX7 -- a stored UTC stamp


def day_bounds(day: dt.date) -> tuple[str, str]:
    """The record's spellings of the start of `day` and of the next day, in the shown zone."""
    from moxi import times

    zone = times.zone()
    if zone is None:
        start = dt.datetime.combine(day, dt.time()).timestamp()
        end = dt.datetime.combine(day + dt.timedelta(days=1), dt.time()).timestamp()
    else:
        start = dt.datetime.combine(day, dt.time(), tzinfo=zone).timestamp()
        end = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), tzinfo=zone).timestamp()
    return stamp(start), stamp(end)


def local_day(epoch: float) -> str:
    """The date of an epoch second in the shown zone, `YYYY-MM-DD`."""
    from moxi import times

    return times.day(epoch)


# --- messages ----------------------------------------------------------------------------


@dataclass
class Read:
    """One message of the record that a list can show: line zero parsed, its time in
    epoch seconds."""

    msg: Any
    line: machine_line.MachineLine
    at: float

    @property
    def number(self) -> int:
        """The message id as a number, for order."""
        return int(self.msg.id)


def readable(found) -> list[Read]:
    """The messages of `found` whose line zero is a machine line and whose time reads,
    in the order given."""
    out = []
    for msg in found:
        line = machine_line.parse(msg.content)
        at = epoch_of(msg.timestamp)
        if line is not None and at is not None:
            out.append(Read(msg=msg, line=line, at=at))
    return out


def book_rows(conn: sqlite3.Connection, ids) -> dict[str, list[dict[str, Any]]]:
    """Every row the books hold for each of `ids`: {message id: [row]}, by qualified
    name, from one query of `queue` and one of `dropped`."""
    mids = sorted({int(i) for i in ids})
    if not mids:
        return {}
    return _rows_where(conn, f"message_id IN ({', '.join('?' * len(mids))})", mids)


def _rows_where(conn: sqlite3.Connection, where: str,
                params: list) -> dict[str, list[dict[str, Any]]]:
    # The `queue` and `dropped` rows `where` keeps, as `page.DELIVERY`s: {message id:
    # [row]}, by qualified name. `where` holds only `?` marks and column names.
    out: dict[str, list[dict[str, Any]]] = {}
    for mid, name, state, held, once in conn.execute(
            f"SELECT message_id, name, state, held, digested_once FROM queue WHERE {where}",
            params):
        out.setdefault(str(mid), []).append(
            {"qualified": name, "state": state, "held": bool(held),
             "takeable": not once})
    for mid, name, reason in conn.execute(
            f"SELECT message_id, name, reason FROM dropped WHERE {where}", params):
        out.setdefault(str(mid), []).append(
            {"qualified": name, "state": reason, "held": False, "takeable": False})
    # A message sent into a terminal that hasn't shown it: no row, an open hand.
    for mid, name in _open_hands(conn, where, params):
        out.setdefault(str(mid), []).append(
            {"qualified": name, "state": "handed", "held": False, "takeable": False})
    for rows in out.values():
        rows.sort(key=lambda row: row["qualified"])
    return out


def _open_hands(conn: sqlite3.Connection, where: str, params: list) -> list:
    # Books older than the `hands` table have none.
    try:
        return conn.execute(f"SELECT message_id, name FROM hands WHERE ({where}) AND "
                            "ended_at IS NULL", params).fetchall()
    except sqlite3.OperationalError:
        return []


def _page_body(text: str) -> dict[str, Any]:
    """The prose and any words it doesn't already say, for the page's message reads."""
    carried = words.parse(text)
    if carried is not None:
        before, _, after = text.rpartition(words.last_line(text))
        # Remove the words line's ending when it has one. At EOF, remove the
        # separator that joined the line to the prose.
        _, newline, rest = after.partition("\n")
        if newline:
            text = before + rest
        else:
            text = before.rpartition("\n")[0].removesuffix("\r")
        if carried == words.quotes(text):
            carried = None
    return {"text": text, "said": list(carried.said) if carried else None,
            "asked": carried.asked if carried else None}


def shaped(store: Store, reads: list[Read]) -> list[dict[str, Any]]:
    """`reads` as `page.MESSAGE`s, in the order given: each attributed, and with its rows
    in the books."""
    rows = book_rows(store.conn, [r.msg.id for r in reads])
    out = []
    for r in reads:
        author = attribution.from_record(store.conn, r.msg)
        out.append({
            "message_id": str(r.msg.id),
            "at": float(r.at),
            "author": author.qualified,
            "author_tier": author.tier,
            "to": list(r.line.recipients),
            "posture": r.line.posture,
            "reply_to": r.line.reply_to,
            **_page_body(r.line.text),
            "withdrawn": bool(r.msg.withdrawn_at),
            "rows": rows.get(str(r.msg.id), []),
        })
    return out


def _back_through_day(store: Store, before: str, start: str, end: str) -> list[Read]:
    # Newest first from `before`, a page at a time, until a message older than the day's
    # start: the messages in between that fall on the day.
    found: list[Read] = []
    cursor = before
    while True:
        page = store.record.history(store.room, before=cursor, limit=DAY_PAGE)
        for msg in reversed(page):
            if msg.timestamp < start:
                return found
            if msg.timestamp < end:
                found.extend(readable([msg]))
        if len(page) < DAY_PAGE:
            return found
        cursor = page[0].id


def messages(call: Any) -> dict[str, Any]:
    """`GET /api/messages?day=&before=&limit=`: the day's messages below `before`,
    newest first, the newest `limit` of them (12 by default); `more`, the day's messages
    below the last one sent; `earlier`, the messages before the day. Today is read
    whole from its start; a day before today is read back from `before`, which it needs.
    A failure is a 200 with `state` `error`, never a 500."""
    query = call.query
    today = _today()
    empty = {"today": today.isoformat(), "day": today.isoformat(), "messages": [],
             "more": 0, "earlier": None}

    def read() -> dict[str, Any]:
        day = _day(query.get("day"), today)
        before = query_id(query.get("before"))
        limit = _limit(query.get("limit"), LIMIT)
        if day != today and before is None:
            raise _Refused(NO_CURSOR)
        out = {**empty, "day": day.isoformat()}
        with opened() as store:
            if store is None:
                return out
            start, end = day_bounds(day)
            if day == today:
                found = readable(store.record.since(store.room, start))
                if before is not None:
                    found = [r for r in found if r.number < int(before)]
            else:
                found = _back_through_day(store, before, start, end)
            found.sort(key=lambda r: r.number, reverse=True)
            out["messages"] = shaped(store, found[:limit])
            out["more"] = max(0, len(found) - limit)
            out["earlier"] = earlier(store, start)
        return out

    return answer(empty, read)


def earlier(store: Store, start: str) -> dict[str, Any] | None:
    """The messages a list can show before `start`, from one `count_before`: how many,
    the newest one's local day, the oldest one's time, and the cursor that reads the
    newest one's day (its id plus one). None when there are none."""
    count, first, last, last_id = store.record.count_before(store.room, start)
    if not count:
        return None
    first_at, last_at = epoch_of(first), epoch_of(last)
    if first_at is None or last_at is None:
        return None
    return {"day": local_day(last_at), "count": int(count), "first_at": float(first_at),
            "before": str(int(last_id) + 1)}


# --- who wrote it ------------------------------------------------------------------------


@dataclass(frozen=True)
class Authored:
    """What the reply rule needs of a message's author: its qualified name, whether its
    attribution is `verified`, and whether it is the operator (tier `operator`, whatever
    name the directory gives the operator)."""

    qualified: str
    verified: bool
    is_operator: bool


def authored(conn: sqlite3.Connection, msg) -> Authored:
    """`attribution.from_record`'s answer in short. An agent's or a module's post is
    named by its `author_id` and is always verified, so it needs no directory query;
    any other kind is attributed in full."""
    if msg.author_kind in (AUTHOR_IDENTITY, AUTHOR_RESERVED):
        name, scope = split_tag(msg.author_id)
        return Authored(qualify(name, scope or GLOBAL), verified=True, is_operator=False)
    author = attribution.from_record(conn, msg)
    return Authored(author.qualified, verified=author.attribution == attribution.VERIFIED,
                    is_operator=author.tier == attribution.TIER_OPERATOR)


def sent_entry(r: Read, who: Authored) -> SentEntry:
    """One read message as the reply rule reads it (`replies`)."""
    return SentEntry(id=str(r.msg.id), author=who.qualified, tags=tuple(r.line.recipients),
                     posture=r.line.posture, reply_to=r.line.reply_to, at=r.at,
                     verified=who.verified)


# --- /api/mail-state ---------------------------------------------------------------------


def mail_state(call: Any) -> dict[str, Any]:
    """`GET /api/mail-state`: `queued`, `owed`, `asks`, `last` and `operator_names`
    (`page.MAIL_STATE`), from the books and one read of the record's last `ASK_TTL`. It
    asks the daemon nothing. A failure is a 200 with `state` `error`, never a 500."""
    empty = {"today": _today().isoformat(), "queued": [], "owed": [], "asks": [],
             "last": [], "operator_names": [OPERATOR_NAME]}

    def read() -> dict[str, Any]:
        out = dict(empty)
        with opened() as store:
            if store is None:
                return out
            now = time.time()
            found = readable(store.record.since(store.room,
                                                stamp(now - constants.ASK_TTL)))
            found.sort(key=lambda r: r.number)
            items = []
            for r in found:
                who = authored(store.conn, r.msg)
                items.append((r, who, sent_entry(r, who)))
            rows = store.conn.execute(
                "SELECT name, message_id, state FROM queue ORDER BY name, message_id"
            ).fetchall()
            rows += [(name, mid, "handed") for mid, name in _open_hands(store.conn, "1", [])]
            him = directory.operator_names(store.conn)
            held = {(name, str(mid)) for name, mid, _ in rows}
            operator_replies = [e for _, who, e in items if who.is_operator]
            out["queued"] = _queued(store, rows, {e.id: who for _, who, e in items}, him)
            out["owed"] = _owed(items, now, store.conn, operator_replies)
            out["asks"] = _asks(items, now, held, him, operator_replies) + [
                {"asker": one["author"], "awaited": OPERATOR_NAME, "message_id": one["message_id"],
                 "at": one["at"], "read": False if (OPERATOR_NAME, one["message_id"]) in held else None}
                for one in out["owed"]
            ]
            out["last"] = _last(items)
            out["operator_names"] = sorted(him)
        return out

    return answer(empty, read)


def _queued(store: Store, rows, known: dict[str, Authored],
            him: frozenset[str]) -> list[dict[str, Any]]:
    # Per address, its waiting and in-session rows, and the waiting rows' authors in
    # message order, each once, each marked when it is the operator. An author outside
    # the read is looked up by id.
    out: dict[str, dict[str, Any]] = {}
    for name, mid, state in rows:
        entry = out.setdefault(name, {"qualified": name, "waiting": 0, "handed": 0,
                                      "from": []})
        if state != "waiting":
            entry["handed"] += 1
            continue
        entry["waiting"] += 1
        who = known.get(str(mid))
        if who is None:
            msg = store.record.get_message(str(mid))
            if msg is None:
                continue
            who = known[str(mid)] = authored(store.conn, msg)
        if all(author["qualified"] != who.qualified for author in entry["from"]):
            entry["from"].append({"qualified": who.qualified,
                                  "is_operator": who.qualified in him})
    return [out[name] for name in sorted(out)]


def _owed(items, now: float, conn: sqlite3.Connection,
          operator_replies: list[SentEntry]) -> list[dict[str, Any]]:
    # The asks to the operator, oldest first, that no message from the operator answers by
    # the shared rule, each with who keeps its questions when a module does (`kept_asks`).
    out = []
    for r, who, ask in items:
        if who.is_operator or not replies.is_ask(ask, now):
            continue
        if not any(tag_matches(tag, OPERATOR_NAME) for tag in ask.tags):
            continue
        if replies.answered(ask.id, ask.author, operator_replies):
            continue
        out.append({"message_id": ask.id, "author": ask.author, "at": float(ask.at),
                    **_page_body(r.line.text)})
    marks = kept_asks.kept(conn, [one["message_id"] for one in out])
    for one in out:
        one["kept_by"] = marks.get(str(one["message_id"]))
    return out


def _asks(items, now: float, held: set[tuple[str, str]], operator_names: frozenset[str],
          operator_replies: list[SentEntry]) -> list[dict[str, Any]]:
    # The newest open ask per pair. A verified operator can answer under any name.
    # `held` is every (name, message id) the books hold a row for.
    by_author: dict[str, list[SentEntry]] = {}
    for _, _, e in items:
        by_author.setdefault(e.author, []).append(e)
    pairs: dict[tuple[str, str], SentEntry] = {}
    for _, who, ask in items:
        if who.is_operator or not replies.is_ask(ask, now):
            continue
        for tag in ask.tags:
            awaited = identity_of(tag)
            if awaited in (ask.author, OPERATOR_NAME):
                continue
            answers = operator_replies if awaited in operator_names else by_author.get(awaited, ())
            if not replies.answered(ask.id, ask.author, answers):
                pairs[(ask.author, awaited)] = ask
    return [{"asker": asker, "awaited": awaited, "message_id": ask.id,
             "at": float(ask.at), "read": False if (awaited, ask.id) in held else None}
            for (asker, awaited), ask in sorted(pairs.items())]


def _last(items) -> list[dict[str, Any]]:
    # Each address's newest message by id, by it or to it.
    last: dict[str, float] = {}
    for _, _, e in items:
        for qualified in (e.author, *(identity_of(tag) for tag in e.tags)):
            last[qualified] = float(e.at)
    return [{"qualified": q, "at": last[q]} for q in sorted(last)]


# --- /api/queue ---------------------------------------------------------------------------


def queue(call: Any) -> dict[str, Any]:
    """`GET /api/queue?name=`: the messages one address has a row for in the books'
    `queue`, oldest first, at most `QUEUE_CAP`, each with that address's row first in
    its rows; `more`, how many rows are past the last one sent. A failure is a 200 with
    `state` `error`, never a 500."""
    query = call.query
    empty = {"messages": [], "more": 0}

    def read() -> dict[str, Any]:
        name = _address(query.get("name"))
        out = dict(empty)
        with opened() as store:
            if store is None:
                return out
            mids = [str(mid) for (mid,) in store.conn.execute(
                "SELECT message_id FROM queue WHERE name = ? ORDER BY message_id",
                (name,))]
            mids = sorted(set(mids) | {str(mid) for mid, _ in _open_hands(
                store.conn, "name = ?", [name])}, key=int)
            found: list[Read] = []
            taken = 0
            for mid in mids:
                if len(found) == QUEUE_CAP:
                    break
                taken += 1
                msg = store.record.get_message(mid)
                if msg is not None:
                    found.extend(readable([msg]))
            sent = shaped(store, found)
            for m in sent:
                m["rows"].sort(key=lambda row: row["qualified"] != name)
            out["messages"] = sent
            out["more"] = len(mids) - taken
        return out

    return answer(empty, read)


# --- /api/thread --------------------------------------------------------------------------


class _Pair:
    """Which messages are between `a` and `b`, or, without `b`, by or to `a`: by one
    with a tag naming the other by the one rule (`scoping.identity_of`).

    A message's author is read from its `author_id` with its `author_kind`, with no
    directory query: an agent's or a module's `author_id` is its qualified name, and
    the operator's kinds are the operator. An address is the operator when it is
    `operator` or a name the directory gives the operator (read once per read); a tag
    naming `operator` names the operator. Any other kind (a webhook's) is attributed once per author.
    """

    def __init__(self, conn: sqlite3.Connection, a: str, b: str | None) -> None:
        self.conn = conn
        self.a, self.b = a, b
        self.him = directory.operator_names(conn)
        # A tag naming either side spells that side's name, so a line zero without it
        # is passed over before it is parsed.
        self.spelled = {side: (split_tag(side)[0], *((OPERATOR_NAME,) if side in self.him
                                                     else ()))
                        for side in (a, b) if side is not None}
        self._others: dict[tuple, frozenset[str]] = {}

    def author_of(self, msg) -> frozenset[str]:
        # The addresses the message's author is.
        kind = msg.author_kind
        if kind in (AUTHOR_IDENTITY, AUTHOR_RESERVED):
            name, scope = split_tag(msg.author_id)
            return frozenset({qualify(name, scope or GLOBAL)})
        if kind in (AUTHOR_OPERATOR, AUTHOR_OPERATOR_OLD):
            return self.him
        key = (kind, msg.author_id, msg.author_display)
        if key not in self._others:
            self._others[key] = frozenset({authored(self.conn, msg).qualified})
        return self._others[key]

    def _names(self, line: machine_line.MachineLine, side: str) -> bool:
        return any(tag_matches_address(tag, side, operator=side in self.him)
                   for tag in line.recipients)

    def _spells(self, msg, side: str) -> bool:
        zero = msg.content.partition("\n")[0]
        return any(word in zero for word in self.spelled[side])

    def match(self, msg) -> Read | None:
        """`msg` as a `Read` when it is a listable message of the pair, else None."""
        author = self.author_of(msg)
        a, b = self.a, self.b
        if b is None:
            if a not in author and not self._spells(msg, a):
                return None
        elif not ((a in author and self._spells(msg, b))
                  or (b in author and self._spells(msg, a))):
            return None
        found = readable([msg])
        if not found:
            return None
        line = found[0].line
        if b is None:
            keep = a in author or self._names(line, a)
        else:
            keep = ((a in author and self._names(line, b))
                    or (b in author and self._names(line, a)))
        return found[0] if keep else None


def thread(call: Any) -> dict[str, Any]:
    """`GET /api/thread?a=&b=&before=&after=&oldest=&limit=`: the messages between the
    addresses `a` and `b`, or by or to `a` without `b`, oldest first: the newest `limit`
    (6 by default) below `before`, read newest first back through the whole record, with
    `earlier`, the pair's messages before the oldest sent; or, with `after`, every one
    above it and `changed`, the books' rows of the messages from `oldest` (the oldest the
    page holds) to `after`: `a`'s and `b`'s, or, without `b`, every row of `a`'s
    messages. `count_today` is the pair's messages today. A failure is a 200 with `state`
    `error`, never a 500."""
    query = call.query
    today = _today()
    empty = {"today": today.isoformat(), "messages": [], "count_today": 0,
             "earlier": None, "changed": None}

    def read() -> dict[str, Any]:
        a = _address(query.get("a"))
        b = query.get("b")
        if b is not None:
            b = _address(b)
        before = query_id(query.get("before"))
        after = query_id(query.get("after"))
        oldest = query_id(query.get("oldest"))
        limit = _limit(query.get("limit"), THREAD_LIMIT)
        if before is not None and after is not None:
            raise _Refused(BAD_QUERY)
        if oldest is not None and (after is None or int(oldest) > int(after)):
            raise _Refused(BAD_QUERY)
        out = dict(empty)
        with opened() as store:
            if store is None:
                return out
            pair = _Pair(store.conn, a, b)
            if after is None:
                found, out["earlier"] = _back_through(store, pair, before, limit)
            else:
                found = [r for r in map(pair.match,
                                        store.record.history(store.room, after=after))
                         if r is not None]
                out["changed"] = _changed(store, pair, oldest, after)
            out["messages"] = shaped(store, found)
            start, _ = day_bounds(today)
            out["count_today"] = sum(pair.match(msg) is not None
                                     for msg in store.record.since(store.room, start))
        return out

    return answer(empty, read)


def _back_through(store: Store, pair: _Pair, before: str | None,
                  limit: int) -> tuple[list[Read], dict[str, Any] | None]:
    # The record newest first from `before`, a page at a time, to its start: the
    # newest `limit` of the pair's messages, oldest first, and how many come before
    # them with the oldest one's time.
    kept: list[Read] = []
    count, first_at = 0, 0.0
    cursor = before
    while True:
        page = store.record.history(store.room, before=cursor, limit=THREAD_PAGE)
        for msg in reversed(page):
            r = pair.match(msg)
            if r is None:
                continue
            if len(kept) < limit:
                kept.append(r)
            else:
                count += 1
                first_at = r.at
        if len(page) < THREAD_PAGE:
            break
        cursor = page[0].id
    kept.reverse()
    return kept, ({"count": count, "first_at": float(first_at)} if count else None)


def _changed(store: Store, pair: _Pair, oldest: str | None,
             after: str) -> list[dict[str, Any]]:
    # The read state of every recipient the view shows, for the messages from `oldest`
    # (from the first, when it is None) to `after`, by message id: bounded by what the
    # page holds, so its cost follows the view, not the books. Between two names: each
    # message with a row for `a` or `b`, with those rows. By or to one name: each of its
    # messages with a row for any name, with all its rows; a message with no row for
    # `a` is read from the record to see whether it is `a`'s.
    span = [int(oldest) if oldest is not None else 0, int(after)]
    if pair.b is not None:
        rows = _rows_where(store.conn, "name IN (?, ?) AND message_id BETWEEN ? AND ?",
                           [pair.a, pair.b, *span])
    else:
        rows = _rows_where(store.conn, "message_id BETWEEN ? AND ?", span)
        for mid in list(rows):
            if any(row["qualified"] == pair.a for row in rows[mid]):
                continue
            msg = store.record.get_message(mid)
            if msg is None or pair.match(msg) is None:
                del rows[mid]
    return [{"message_id": mid, "rows": rows[mid]} for mid in sorted(rows, key=int)]


# --- /api/name-of --------------------------------------------------------------------------


def name_of(call: Any) -> dict[str, Any]:
    """`GET /api/name-of?session=`: the names comms bound to the session id `session`,
    one per span it held one, newest first (`spans.py`): `qualified`, `from` and `until`
    in epoch seconds, `until` null while the span is open. A session comms never bound, or
    whose spans it no longer keeps, answers none. A failure is a 200 with `state` `error`,
    never a 500."""
    query = call.query
    empty: dict[str, Any] = {"spans": []}

    def read() -> dict[str, Any]:
        session = _address(query.get("session"))
        out = dict(empty)
        with books() as conn:
            if conn is None:
                return out
            kept = []
            for qualified, start, end in spans.of_session(conn, session):
                from_at = epoch_of(start)
                if from_at is None:
                    continue
                kept.append({"qualified": qualified, "from": from_at,
                             "until": None if end is None else epoch_of(end)})
            out["spans"] = kept
        return out

    return answer(empty, read)


# --- /api/senders -------------------------------------------------------------------------


def _epoch(raw: int | None) -> float | None:
    """A query's time, whole epoch seconds, or None when it is absent."""
    if raw is None:
        return None
    if raw < 0:
        raise _Refused(BAD_QUERY)
    return float(raw)


def senders(call: Any) -> dict[str, Any]:
    """`GET /api/senders?name=&since=&until=`: who mailed the address `name` from `since`
    to `until` (whole epoch seconds, both ends kept; without `until`, to now): each
    author, with how many of its messages name `name` and the newest one's time, most
    first, then the newest first; and `sent`, how many messages `name` wrote then. A
    message `name` wrote to itself counts in `sent` alone. Withdrawn messages count
    nowhere, and so do those no list shows (prose). A failure is a 200 with `state`
    `error`, never a 500."""
    query = call.query
    empty: dict[str, Any] = {"senders": [], "sent": 0}

    def read() -> dict[str, Any]:
        name = _address(query.get("name"))
        since = _epoch(query.get("since"))
        until = _epoch(query.get("until"))
        if since is None or (until is not None and until < since):
            raise _Refused(BAD_QUERY)
        out = dict(empty)
        with opened() as store:
            if store is None:
                return out
            pair = _Pair(store.conn, name, None)
            last = None if until is None else stamp(until)
            counts: dict[str, list] = {}
            sent = 0
            # The record's query stops at `until`: nothing after the span is read.
            for msg in store.record.since(store.room, stamp(since), until=last):
                if msg.withdrawn_at:
                    continue
                r = pair.match(msg)
                if r is None:
                    continue
                if name in pair.author_of(msg):
                    sent += 1
                    continue
                author = authored(store.conn, msg).qualified
                entry = counts.setdefault(author, [0, 0.0])
                entry[0] += 1
                entry[1] = max(entry[1], r.at)
            ranked = sorted(counts.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))
            out["senders"] = [{"qualified": q, "count": n, "at": float(newest)}
                              for q, (n, newest) in ranked]
            out["sent"] = sent
        return out

    return answer(empty, read)


# --- /api/notices -------------------------------------------------------------------------


def notices(call: Any) -> dict[str, Any]:
    """`GET /api/notices`: unresolved expiry obligations newest first, from the same
    durable list as `moxi comms notices`. A failure is a 200 with `state` `error`."""
    from . import expiry_notices

    return answer({"notices": []}, lambda: {"notices": expiry_notices.rows()})


__all__ = ["BAD_QUERY", "DAY_PAGE", "LIMIT", "MESSAGE_ID_MAX", "NO_CURSOR", "QUEUE_CAP", "READ_ERROR",
           "THREAD_LIMIT", "THREAD_PAGE", "Authored", "Read", "Store", "answer", "authored",
           "book_rows", "books", "day_bounds", "earlier", "is_message_id", "local_day", "mail_state",
           "messages", "name_of", "notices", "senders",
           "opened", "query_id", "queue", "readable", "sent_entry", "shaped", "stamp",
           "thread"]
