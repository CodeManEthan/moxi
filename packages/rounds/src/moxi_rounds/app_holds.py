"""The questions a chat app holds: who a recorded question was put to, and the record of
the holds let go.

**A put.** A `question.put` event that carries `to`, the names comms resolved for the
message that put the question, is a put to each of them. It is known by its holder (the
round or project whose log holds it), the question's id and the event's number in that
log (`Put.key`), and its `record`, the message's pointer, is the proof it was delivered.
A put without `to`, written before rounds kept the recipients, names nobody: it is never
a hold.

**A hold.** Only a put to a name a chat app acts as (`chat_activity`'s `identities`,
handed in by the caller, never judged from a name's shape) holds anything. A recorded,
open question with no answered mark, put to such an identity, is held by it from that
put on. Every put of the question to that identity that no row of the record ends is
part of one hold, whoever put it; the putters are the distinct actors of those puts. A
question that was moved is held as the record it is now, and counted once. A question
that is answered, ruled, parked, withdrawn, or in a round that ended is held by nobody,
whatever the puts say; nothing here reverses that.

**The record** (`app-holds.jsonl`, `JOURNAL`) is one row per let-go: the puts it ends,
for which identities, the reason, the putters and the batch each putter is owed a
message for, written in one durable append under the record's own lock. The record
holds no question state: that is read from rounds' logs, always before the lock is
taken, so no step holds two logs' locks at once.

**The held set** (`held`) is worked out from the puts and the record each time. What it
reads of each log, the puts that carry `to` and the state of each question, is kept in a
cache (`app-holds-cache.json`, `CACHE`) stamped with each log's size and change time, so
only the logs that changed are read again. The cache is no authority: removed, it is
built again from the logs.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from moxi import files, times

from . import folders, log, paths, pointers, questions
from . import state as states
from .errors import Locked, NoLog, RoundsError, UnfencedTest

#: The record of the holds let go, under rounds' state folder.
JOURNAL = "app-holds.jsonl"
#: What the held set reads of each log, under rounds' cache folder.
CACHE = "app-holds-cache.json"
#: The cache's format; a cache of another is read as none.
CACHE_VERSION = 2
#: A row of the record that lets holds go, and one that says a putter's message for a
#: release was handed to comms' teller.
RELEASE = "release"
TOLD = "told"
#: The reasons a hold is let go: the app's quiet spell, the count past the most held,
#: and the operator's word to set the question aside (also the `answer` kind).
QUIET = "quiet"
COUNT = "count"
SET_ASIDE = "set-aside"
REASONS = (QUIET, COUNT, SET_ASIDE)
#: How long an append waits for the record's lock, in seconds.
LOCK_S = 30.0
#: How long a put, a completed call's callback and a set-aside wait for it: a lock not
#: had in that time leaves the work to the next pass (a set-aside says it was not taken).
LOCK_SHORT_S = 2.0
#: How long a drain can start new attempts, in seconds. An attempt already in comms
#: can finish after this time.
DRAIN_S = 8.0
#: The record's lock within this process: the connector's callbacks after two calls can
#: run in two threads at once, and the file lock is not re-entrant.
_APPENDING = threading.Lock()
_SENDER_THREAD = "rounds-app-holds-sender"
_sender_lock = threading.Lock()
_sender: threading.Thread | None = None
_send_requests: dict[Path, tuple[Mapping, Mapping | None]] = {}
_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Put:
    """One `question.put` that names its recipients: the log's `holder`, the question's
    id, the event's number `n`, the message's pointer `record`, the names in `to`, who
    put it (`by`, the event's actor) and when (`at`)."""

    holder: str
    question: str
    n: int
    record: str
    to: tuple[str, ...]
    by: str
    at: str

    @property
    def key(self) -> str:
        """The put's name in the record: `<holder>:<question>#<n>`."""
        return f"{self.holder}:{self.question}#{self.n}"

    @property
    def message(self) -> str | None:
        """The id of the comms message that put it, or None when `record` names none."""
        if not self.record.startswith(f"{pointers.COMMS}:"):
            return None
        return self.record.partition(":")[2] or None


@dataclass(frozen=True)
class Hold:
    """One question held by one identity: the question's current `ref`, the `identity`,
    and the puts of it to that identity that nothing has let go, oldest first."""

    ref: str
    identity: str
    puts: tuple[Put, ...]

    @property
    def putters(self) -> tuple[str, ...]:
        """Who put it, each once, in the order they first did."""
        return tuple(dict.fromkeys(put.by for put in self.puts))

    @property
    def latest(self) -> Put:
        """The newest put."""
        return self.puts[-1]


def journal_file(env=None) -> Path:
    """The record of the holds let go."""
    return paths.state_dir(env) / JOURNAL


def cache_file(env=None) -> Path:
    """The held set's cache of what each log says."""
    return paths.cache_dir(env) / CACHE


def read_journal(*, env=None) -> list[dict]:
    """Every readable row of the record, oldest first; none when it is missing."""
    target = journal_file(env)
    if not target.exists():
        return []
    return [row for row in files.read_records(target) if isinstance(row, dict)]


def _mend(target: Path) -> None:
    """When the record's last byte is not a newline (a writer killed mid-line), write
    one, so the next row never joins the torn one and the reader keeps it. Reads the last
    byte alone unless it mends. Called under the record's lock."""
    data = b""
    try:
        with open(target, "rb") as fh:
            end = fh.seek(0, os.SEEK_END)
            if end:
                fh.seek(end - 1)
                if fh.read(1) != b"\n":
                    fh.seek(0)
                    data = fh.read()
    except FileNotFoundError:
        return
    if data:
        # A mend that can't write raises, as a row that can't be written does: a row
        # appended after the torn line would join it and be lost.
        files.atomic_write(target, data + b"\n")


@contextmanager
def _locked(target: Path, timeout_s: float) -> Iterator[None]:
    """The record's lock, in this process and on disk, waiting at most `timeout_s`;
    `Locked` when it is not had in that time."""
    lock = target.with_name(target.name + ".lock")
    started = time.monotonic()
    if not _APPENDING.acquire(timeout=max(0.0, timeout_s)):
        raise Locked(lock, None, timeout_s)
    try:
        left = max(0.0, timeout_s - (time.monotonic() - started))
        try:
            held = files.lock(lock, timeout_s=left)
            held.__enter__()
        except files.LockTimeout as exc:
            raise Locked(lock, getattr(exc, "holder", None), timeout_s) from None
        try:
            yield
        finally:
            held.__exit__(None, None, None)
    finally:
        _APPENDING.release()


def append(rows, *, env=None, now: float | None = None, wanted=None,
           timeout_s: float = LOCK_S) -> list[dict]:
    """Append rows durably under the record's lock, each stamped with its time and a
    batch id, and return what was written. `rows` is the rows, or a plan: a callable
    given the record as it stands under the lock that returns them, so what a row holds
    is worked out from that record and not from an earlier read. `wanted(journal, row)`,
    when given, is asked of each row with the record as it stands, and the row is
    written only when it answers true (or a changed row, which is written in its place).
    The lock waits at most `timeout_s` (`Locked` after it) and is held for the record
    alone: no question state is read under it. A torn last line is closed first, and the
    rows are read back before they are reported written: a row that can't be read back
    raises `RoundsError`."""
    target = journal_file(env)
    target.parent.mkdir(parents=True, exist_ok=True)
    stamp = log.stamp(time.time() if now is None else now)
    written: list[dict] = []
    with _locked(target, timeout_s):
        _mend(target)
        journal = read_journal(env=env)
        planned = rows(list(journal)) if callable(rows) else rows
        for row in planned:
            row = {"at": stamp, "batch": secrets.token_hex(8), **row}
            if wanted is not None:
                kept = wanted(journal, row)
                if not kept:
                    continue
                if isinstance(kept, dict):
                    row = kept
            files.append_record(target, row, max_bytes=None, durable=True)
            journal.append(row)
            written.append(row)
        if written:
            back = files.read_records(target, tail=len(written))
            if [one.get("batch") for one in back] != [one["batch"] for one in written]:
                raise RoundsError(f"what was written to {target} can't be read back",
                                  "nothing it says is taken; the next pass looks again")
    return written


def ended(journal: Iterable[Mapping]) -> set[tuple[str, str]]:
    """Each `(put key, identity)` a row of the record let go."""
    found: set[tuple[str, str]] = set()
    for row in journal:
        if row.get("event") != RELEASE:
            continue
        for item in row.get("items") or ():
            if not isinstance(item, Mapping):
                continue
            for identity, keys in (item.get("ends") or {}).items():
                found.update((str(key), str(identity)) for key in keys or ())
    return found


# -- what each log says -----------------------------------------------------------------

def _summary(holder: str, events: list[dict]) -> dict:
    """What the held set needs of one log: its puts that name recipients, and each
    question's id with whether it is held at all (open, unanswered, in a round that has
    not ended), plus the source and destination refs of its moves."""
    folded = states.fold(events)
    puts = []
    for event in events:
        if event.get("type") != "question.put" or not isinstance(event.get("to"), list):
            continue
        record = event.get("record")
        if not isinstance(record, str) or not isinstance(event.get("id"), str):
            continue
        puts.append({"id": event["id"], "n": int(event.get("n") or 0), "record": record,
                     "to": [str(one) for one in event["to"] if isinstance(one, str)],
                     "by": str(event.get("actor") or ""), "at": str(event.get("at") or "")})
    found = {}
    for question in folded.questions:
        if question.id is None:
            continue
        moved = question.state == questions.MOVED or question.moved_to is not None
        holdable = (not moved and folded.ended is None and question.answered is None
                    and questions.current(question, folded) == questions.OPEN)
        source = question.moved_from if isinstance(question.moved_from, str) else None
        if source and ":" not in source:
            source = f"{holder.partition('/')[0]}:{source}"
        found[question.id] = {"open": holdable, "from": source,
                              "other": _other_record(holder, question) if moved else None}
    return {"holder": holder, "puts": puts, "questions": found}


def _other_record(holder: str, question: states.Question) -> str | None:
    """The record a moved question became, as a full ref."""
    other = question.moved_to
    if not isinstance(other, str) or not other:
        return None
    if "/" in other and ":" in other:
        return other
    return f"{holder.partition('/')[0]}:{other}"


def _stamp(path: Path) -> list[int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return [st.st_size, st.st_mtime_ns]


def _places(settings) -> list[tuple[str, Path]]:
    homes, _errors = folders.homes(settings)
    places: list[tuple[str, Path]] = []
    for home in homes:
        places.append((home.project, Path(log.project_log(home.rounds_dir))))
        places += [(f"{home.project}/{slug}", Path(log.round_log(home.round_dir(slug))))
                   for slug in folders.slugs(home.rounds_dir)]
    return places


def _read_cache(env) -> dict:
    try:
        raw = json.loads(cache_file(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict) or raw.get("v") != CACHE_VERSION:
        return {}
    logs = raw.get("logs")
    return logs if isinstance(logs, dict) else {}


def summaries(*, settings=None, env=None) -> list[dict]:
    """What every log of every project says, each read again only when its size or
    change time moved since the cache was written. A log that can't be read is left
    out."""
    cached = _read_cache(env)
    fresh: dict[str, dict] = {}
    changed = False
    for holder, path in _places(settings):
        stamp = _stamp(path)
        if stamp is None:
            continue
        kept = cached.get(str(path))
        if isinstance(kept, dict) and kept.get("stamp") == stamp:
            fresh[str(path)] = kept
            continue
        try:
            events = log.read(path)
        except NoLog:
            continue
        except UnfencedTest:
            raise
        except (OSError, RoundsError, ValueError):
            continue
        fresh[str(path)] = {"stamp": stamp, **_summary(holder, events)}
        changed = True
    if changed or set(fresh) != set(cached):
        try:
            target = cache_file(env)
            target.parent.mkdir(parents=True, exist_ok=True)
            files.atomic_write(target, json.dumps({"v": CACHE_VERSION, "logs": fresh}))
        except OSError:
            pass  # the cache is no authority: the next read builds it again
    return list(fresh.values())


# -- the held set -----------------------------------------------------------------------

@dataclass(frozen=True)
class Read:
    """The held set as one read found it: each hold, keyed by `(ref, identity)`, what
    each question's record says (`open`, by ref: whether it can be held), the record
    each moved one became (`moves`), and every put that names recipients, by the
    question's current ref (`puts`), in move order and then log order, including puts
    a row ended."""

    holds: Mapping[tuple[str, str], Hold]
    open: Mapping[str, bool]
    moves: Mapping[str, str] = field(default_factory=dict)
    puts: Mapping[str, tuple[Put, ...]] = field(default_factory=dict)

    def current(self, ref: str) -> str:
        """The record `ref` is now, following its moves."""
        return _current(ref, self.moves)

def _current(ref: str, moves: Mapping[str, str]) -> str:
    seen = {ref}
    while ref in moves:
        ref = moves[ref]
        if ref in seen:
            break
        seen.add(ref)
    return ref


def _chain(ref: str, moves: Mapping[str, str], sources: Mapping[str, str]) -> list[str]:
    """From the first record to the current one. Both records must name each move.
    A cycle has no current record and contributes no puts."""
    if ref in moves:
        return []
    chain = [ref]
    while (source := sources.get(ref)) is not None and moves.get(source) == ref:
        chain.append(source)
        ref = source
    chain.reverse()
    return chain


def read(identities: Iterable[str] | None, *, settings=None, env=None,
         journal: list[dict] | None = None) -> Read:
    """The questions `identities` hold now (see the module's text); None reads every
    name a put names. `journal` is the record as already read; read now when left
    out."""
    wanted = None if identities is None else {str(one) for one in identities}
    logs = summaries(settings=settings, env=env)
    moves: dict[str, str] = {}
    sources: dict[str, str] = {}
    status: dict[str, bool] = {}
    for one in logs:
        for qid, question in one["questions"].items():
            ref = f"{one['holder']}:{qid}"
            status[ref] = bool(question.get("open"))
            if question.get("other"):
                moves[ref] = str(question["other"])
            if question.get("from"):
                sources[ref] = str(question["from"])
    gone = ended(read_journal(env=env) if journal is None else journal)
    by_record: dict[str, list[Put]] = {}
    for one in logs:
        for raw in one["puts"]:
            put = Put(holder=one["holder"], question=raw["id"], n=int(raw["n"]),
                      record=raw["record"], to=tuple(raw["to"]), by=raw["by"],
                      at=raw["at"])
            by_record.setdefault(f"{put.holder}:{put.question}", []).append(put)
    every: dict[str, tuple[Put, ...]] = {}
    grouped: dict[tuple[str, str], list[Put]] = {}
    for ref in dict.fromkeys(_current(ref, moves) for ref in by_record):
        puts = tuple(put for segment in _chain(ref, moves, sources)
                     for put in sorted(by_record.get(segment, ()), key=lambda put: put.n))
        if puts:
            every[ref] = puts
        if status.get(ref):
            for put in puts:
                for identity in dict.fromkeys(put.to):
                    if (wanted is None or identity in wanted) and (
                            (put.key, identity) not in gone):
                        grouped.setdefault((ref, identity), []).append(put)
    holds = {key: Hold(ref=key[0], identity=key[1], puts=tuple(puts))
             for key, puts in grouped.items()}
    return Read(holds=holds, open=status, moves=moves, puts=every)


def _without(found: Read, gone: set[tuple[str, str]]) -> Read:
    """`found` with the puts a row of the record already ended taken out of its holds;
    a hold with no put left is no hold."""
    holds = {}
    for key, hold in found.holds.items():
        puts = tuple(put for put in hold.puts if (put.key, hold.identity) not in gone)
        if puts:
            holds[key] = Hold(ref=hold.ref, identity=hold.identity, puts=puts)
    return Read(holds=holds, open=found.open, moves=found.moves, puts=found.puts)


def held(identities: Iterable[str], *, settings=None, env=None) -> list[Hold]:
    """The holds `identities` have now, ordered by identity, then by latest put, then by
    ref and event number."""
    found = read(identities, settings=settings, env=env)
    return sorted(found.holds.values(),
                  key=lambda hold: (hold.identity, hold.latest.at, hold.ref, hold.latest.n))


# -- the releases -----------------------------------------------------------------------

#: The comms interface that records the chat's calls and receipts (`chat_activity`) and
#: tells where a process stands (`session_place`).
INTERFACE = 16
#: Load comms when it is needed (the default of `comms`).
LOAD = object()
#: Where a release is checked: at a put, after a completed call, on the notice pass.
AT_PUT = "put"
AT_CALL = "call"
AT_PASS = "pass"


def comms_api():
    """comms' API at `INTERFACE`, or None when comms is not installed or is older."""
    from moxi import modules

    if not modules.available("comms"):
        return None
    found = modules.load("comms", interface=INTERFACE)
    return found.api if found.ok else None


def _comms(comms):
    return comms_api() if comms is LOAD else comms


def _setting(settings, key: str, default=None):
    """`settings[key]`, or `default` where a mapping a caller made holds no such key."""
    try:
        return settings[key]
    except KeyError:
        return default


def quiet_minutes(settings) -> int:
    """`notices.chat_quiet_minutes`, 0 for none."""
    return max(0, int(_setting(settings, "notices.chat_quiet_minutes", 0) or 0))


def held_max(settings) -> int:
    """`asking.held_max`, 0 for none."""
    return max(0, int(_setting(settings, "asking.held_max", 0) or 0))


def timer_on(settings) -> bool:
    """`notices.timer`: whether the notice pass runs."""
    return bool(_setting(settings, "notices.timer"))


def _receipts(hold: Hold, activity) -> list:
    """The receipts that say the text of a put of `hold` was handed to its identity."""
    wanted = {put.message for put in hold.puts if put.message is not None}
    return [one for one in activity.receipts
            if one.identity == hold.identity and wanted & set(one.ids)]


def _seen_by_a_later_call(hold: Hold, activity) -> bool:
    """Whether the newest put's text was handed to the app before the start of a
    completed call: the app has had a call to act on it. Sequence numbers settle equal
    times."""
    started = activity.last_started.get(hold.identity)
    if started is None:
        return False
    newest = hold.latest.message
    return any(newest in one.ids and one.seq < started.start_seq
               for one in activity.receipts if one.identity == hold.identity)


def spell(identity: str, activity, minutes: int) -> str | None:
    """The quiet spell `identity` is in, named by the event it counts from, once
    `minutes` have passed since the later of its last completed call and its last
    receipt with no call of it in flight; None otherwise, and with neither."""
    if minutes <= 0 or any(one.identity == identity for one in activity.live):
        return None
    marks = []
    call = activity.completed.get(identity)
    if call is not None:
        marks.append((call.seq if call.seq is not None else call.start_seq,
                      call.end if call.end is not None else call.start))
    receipt = activity.latest.get(identity)
    if receipt is not None:
        marks.append((receipt.seq, receipt.at))
    if not marks:
        return None
    seq, at = max(marks)
    if activity.now - at < minutes * 60:
        return None
    return f"{identity}@{seq}"


def _row(reason: str, identity: str | None, chosen: list[Hold], *, spell_id=None,
         found: Read | None = None, **more) -> dict:
    """One release row: the holds `chosen` let go, with the batch each putter is owed.
    Each item keeps who made each put it ends (`by`) and the newest put of the question
    the read `found` knew of (`last`), whoever it named: a put after that one is a put
    after the release."""
    items: dict[str, dict] = {}
    batches: dict[str, list[str]] = {}
    for hold in chosen:
        if hold.ref not in items:
            known = found.puts.get(hold.ref, ()) if found is not None else ()
            last = (known or hold.puts)[-1]
            items[hold.ref] = {"ref": hold.ref, "ends": {}, "putters": [], "by": {},
                               "last": last.key}
        item = items[hold.ref]
        item["ends"].setdefault(hold.identity, []).extend(put.key for put in hold.puts)
        item["by"].update((put.key, put.by) for put in hold.puts)
        for putter in hold.putters:
            if putter not in item["putters"]:
                item["putters"].append(putter)
            refs = batches.setdefault(putter, [])
            if hold.ref not in refs:
                refs.append(hold.ref)
    row = {"event": RELEASE, "reason": reason, "identity": identity,
           "items": list(items.values()), "putters": batches, **more}
    if spell_id is not None:
        row["spell"] = spell_id
    return row


def _plan(found: Read, activity, *, settings, quiet: bool) -> list[dict]:
    """The rows that let go of what `found` holds, by quiet (when `quiet`) and by count."""
    rows: list[dict] = []
    minutes = quiet_minutes(settings) if quiet else 0
    most = held_max(settings)
    by_identity: dict[str, list[Hold]] = {}
    for hold in found.holds.values():
        by_identity.setdefault(hold.identity, []).append(hold)
    for identity, listed in sorted(by_identity.items()):
        listed.sort(key=lambda hold: (hold.latest.at, hold.ref, hold.latest.n))
        spell_id = spell(identity, activity, minutes)
        if spell_id is not None:
            chosen = [hold for hold in listed if _receipts(hold, activity)]
            if chosen:
                rows.append(_row(QUIET, identity, chosen, spell_id=spell_id, found=found))
                listed = [hold for hold in listed if hold not in chosen]
        if most > 0 and len(listed) > most:
            eligible = [hold for hold in listed if _seen_by_a_later_call(hold, activity)]
            chosen = eligible[:len(listed) - most]
            if chosen:
                rows.append(_row(COUNT, identity, chosen, found=found))
    return rows


def _still_wanted(journal: list[dict], row: dict) -> dict | None:
    """`row` as it may still be written beside `journal`: only the puts no row there
    let go, each question and putter only for a put that is left, and nothing when no
    put is left. One put is let go once, and a putter is told of it once."""
    gone = ended(journal)
    items = []
    for item in row["items"]:
        ends = {identity: [key for key in keys if (key, identity) not in gone]
                for identity, keys in item["ends"].items()}
        ends = {identity: keys for identity, keys in ends.items() if keys}
        if not ends:
            continue
        by = item.get("by")
        if isinstance(by, Mapping):
            left = {key for keys in ends.values() for key in keys}
            putters = list(dict.fromkeys(str(by[key]) for keys in ends.values()
                                         for key in keys if key in by))
            by = {key: who for key, who in by.items() if key in left}
            items.append({**item, "ends": ends, "putters": putters, "by": by})
        else:
            items.append({**item, "ends": ends})
    if not items:
        return None
    putters: dict[str, list[str]] = {}
    for item in items:
        for putter in item.get("putters") or ():
            refs = putters.setdefault(str(putter), [])
            if item["ref"] not in refs:
                refs.append(item["ref"])
    order = {putter: index for index, putter in enumerate(row.get("putters") or {})}
    putters = dict(sorted(putters.items(), key=lambda pair: order.get(pair[0], len(order))))
    return {**row, "items": items, "putters": putters}


def release(*, at: str, settings=None, env=None, comms=LOAD,
            timeout_s: float = LOCK_S) -> list[dict]:
    """Let go of the holds that may go now, and return the rows written. `at` says where
    this runs: `AT_PASS`, the notice pass, checks the quiet spell (only while
    `notices.timer` is on) and the count; `AT_PUT` and `AT_CALL` check the count only. A
    release writes its row and the batch each putter is owed in one append and sends
    nothing. Nothing is let go without comms' record of the chat's calls and receipts
    (comms older than `INTERFACE`, or none), and nothing while both
    `notices.chat_quiet_minutes` and `asking.held_max` are 0. A later pass in the same
    quiet spell lets go what an earlier one missed. The record's lock waits at most
    `timeout_s` (`Locked` after it)."""
    from . import settings as own

    settings = own.load() if settings is None else settings
    quiet = at == AT_PASS and timer_on(settings) and quiet_minutes(settings) > 0
    if not quiet and held_max(settings) <= 0:
        return []
    api = _comms(comms)
    read_activity = getattr(api, "chat_activity", None)
    if read_activity is None:
        return []
    identities = tuple(read_activity().identities)
    if not identities:
        return []
    # Question state is read whole before the record's lock is taken.
    found = read(identities, settings=settings, env=env)
    if not found.holds:
        return []
    ids = sorted({put.message for hold in found.holds.values() for put in hold.puts
                  if put.message is not None})
    activity = read_activity(ids)

    def plan(journal: list[dict]) -> list[dict]:
        # Under the record's lock: what may go is worked out from the puts still held
        # once every row there is taken out, so one put is let go once, whatever an
        # earlier pass, a restart or another thread let go meanwhile.
        return _plan(_without(found, ended(journal)), activity, settings=settings,
                     quiet=quiet)

    return append(plan, env=env, wanted=_still_wanted, timeout_s=timeout_s)



# -- setting aside ----------------------------------------------------------------------

def set_aside_on(settings) -> bool:
    """`asking.set_aside`: whether the `answer` tool takes `set-aside`."""
    return bool(_setting(settings, "asking.set_aside"))


@dataclass(frozen=True)
class SetAside:
    """What one call's set-asides did: the rows written, and the named questions that
    were held by nobody (`ignored`, as `<holder> <id>`)."""

    rows: tuple[dict, ...]
    ignored: tuple[str, ...]


def _apps(api, *, env=None) -> set[str]:
    """The names proven to be a chat app's: comms' own (`chat_activity`'s identities)
    where comms gives them; else what this computer's record proves, the identities
    whose holds a row of it let go, since a row lets go of an app's holds alone."""
    read_activity = getattr(api, "chat_activity", None)
    if read_activity is not None:
        try:
            return {str(one) for one in read_activity().identities}
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 - comms can't say: this computer's record can
            pass
    found: set[str] = set()
    for row in read_journal(env=env):
        if row.get("event") != RELEASE:
            continue
        for item in row.get("items") or ():
            if isinstance(item, Mapping):
                found.update(str(one) for one in (item.get("ends") or {}))
    return found


def currents(named: Iterable[tuple[str, str]], *, settings=None, env=None) -> list[str]:
    """The current ref of each named question, `(holder, id)`, following its moves."""
    found = read((), settings=settings, env=env)
    return [found.current(f"{holder}:{item}") for holder, item in named]


def set_aside(named: Iterable[tuple[str, str, str]], *, record: str, settings=None,
              env=None, comms=LOAD, timeout_s: float = LOCK_SHORT_S) -> SetAside:
    """End every current hold of each named question, `(holder, id, said)`, by a chat
    app, in one row for the call: the operator's exact words `said` for each, and the
    call's pointer `record`. Each question stays open on the list: nothing is parked or
    answered. A question no chat app holds is ignored. Sends nothing.

    Only a name proven to be a chat app's holds anything (`_apps`): comms' identities,
    or without comms what this computer's record proves; a question put only to other
    names is ignored. The row is worked out under the record's lock from the puts still
    held there; a lock not had in `timeout_s` raises `Locked`, and nothing is taken."""
    named = list(named)
    apps = _apps(_comms(comms), env=env)
    found = read(sorted(apps), settings=settings, env=env)
    said: dict[str, str] = {}
    for holder, item, words in named:
        said.setdefault(found.current(f"{holder}:{item}"), words)

    def plan(journal: list[dict]) -> list[dict]:
        left = _without(found, ended(journal))
        chosen = [hold for hold in left.holds.values() if hold.ref in said]
        if not chosen:
            return []
        kept = {hold.ref for hold in chosen}
        return [_row(SET_ASIDE, None, chosen, found=left,
                     said={ref: words for ref, words in said.items() if ref in kept},
                     record=record)]

    written = append(plan, env=env, wanted=_still_wanted, timeout_s=timeout_s)
    taken = {item["ref"] for row in written for item in row["items"]}
    ignored = [f"{holder} {item}" for holder, item, _words in named
               if found.current(f"{holder}:{item}") not in taken]
    return SetAside(rows=tuple(written), ignored=tuple(ignored))


# -- the message ------------------------------------------------------------------------

#: The first segment of the teller key of each putter's message: `(TELL_KEY, batch,
#: putter)`.
TELL_KEY = "app-holds"
#: What each reason says in the message.
_WHY = {QUIET: "the chat app was quiet for {quiet} minutes after it was handed them",
        COUNT: "the chat app held more than {most} questions",
        SET_ASIDE: "the operator set them aside"}


def owed(journal: Iterable[Mapping]) -> list[tuple[dict, str]]:
    """Each `(release row, putter)` whose message the teller was never handed."""
    journal = list(journal)
    told = {(row.get("batch"), row.get("putter")) for row in journal
            if row.get("event") == TOLD}
    found = []
    for row in journal:
        if row.get("event") != RELEASE:
            continue
        for putter in row.get("putters") or {}:
            if (row.get("batch"), putter) not in told:
                found.append((dict(row), str(putter)))
    return found


def _left(row: Mapping, refs: Iterable[str], *, settings, env) -> list[str]:
    """The questions of `refs`, of the release `row`, still to name, read afresh, each
    as its current ref and once: open, not answered, ruled, parked, withdrawn or ended,
    and not put to the app again after the puts the row let go. A question put again
    belongs to that later put for good, also once the later put has itself been let go;
    which put is later goes by the order of the put events, never by their times."""
    found = read((), settings=settings, env=env)
    items = {str(item.get("ref")): item for item in row.get("items") or ()
             if isinstance(item, Mapping)}
    named: list[str] = []
    for ref in refs:
        now = found.current(ref)
        if not found.open.get(now) or now in named:
            continue
        item = items.get(ref) or {}
        ends = item.get("ends") or {}
        covered = {str(key) for keys in ends.values() for key in keys or ()}
        apps = {str(one) for one in ends}
        puts = found.puts.get(now, ())
        known = {str(item.get("last") or "")} | covered
        last = next((index for index in range(len(puts) - 1, -1, -1)
                     if puts[index].key in known), None)
        if last is not None and any(apps.intersection(put.to) for put in puts[last + 1:]):
            continue
        named.append(now)
    return named


def words(refs: list[str], *, reason: str, released_at: str, settings) -> str:
    """The message a putter gets: the questions, why and when they went back, and that
    they are open on the operator's list. It asks nothing."""
    why = _WHY.get(reason, reason).format(quiet=quiet_minutes(settings),
                                          most=held_max(settings))
    count = len(refs)
    which = "question" if count == 1 else "questions"
    return (f"{count} {which} you put to the operator through the chat app went back on "
            f"the operator's list at {times.moment(released_at)}, because {why}: "
            f"{', '.join(refs)}. {'It is' if count == 1 else 'They are'} still open there. "
            "Nothing is asked of you, and this message takes no reply.")


def _recheck(settings, env, api):
    """The teller's recheck for a held message: read the questions afresh before every
    try; give the text with those left, or why nothing is left to tell."""
    rows: dict[str, dict] = {}

    def recheck(_told, fields):
        batch = str((fields or {}).get("batch") or "")
        if batch not in rows:
            rows.update((str(one.get("batch")), one) for one in read_journal(env=env)
                        if one.get("event") == RELEASE)
        refs = [str(one) for one in (fields or {}).get("refs") or ()]
        released_at = str((fields or {}).get("released_at") or "")
        row = rows.get(batch, {})
        left = _left(row, refs, settings=settings, env=env)
        if not left:
            return "every question it named is answered, closed or put again"
        return api.Fresh(words(left, reason=str(fields.get("reason") or ""),
                               released_at=released_at, settings=settings))

    return recheck


def _outside(api) -> bool:
    """Whether this process stands outside every session, where held mail is sent."""
    place = getattr(api, "session_place", None)
    if place is None:
        return False
    return place() is None


def _told(journal: list[dict], row: dict) -> dict | None:
    """A `told` row, unless the record already says that putter was told of that batch."""
    if any(one.get("event") == TOLD and one.get("batch") == row.get("batch")
           and one.get("putter") == row.get("putter") for one in journal):
        return None
    return row


class _DrainStopped(Exception):
    """Leave the teller key owed when this process can't start its next try."""


def send_owed(*, settings=None, env=None, comms=LOAD, budget_s: float = DRAIN_S,
              timeout_s: float = LOCK_SHORT_S) -> list[dict]:
    """Send the message each putter is owed, from a process outside every session, and
    return the told rows written. Each goes once, as held mail under rounds' send-only
    name, keyed `(TELL_KEY, batch, putter)`, with no expiry: it wakes no cold session,
    asks nothing and takes no reply, and its text is read afresh before every try.
    Inside a session, or where comms can't tell, with comms older than `INTERFACE` or
    none, nothing is tried and each stays owed. With `notices.chat_quiet_minutes`,
    `asking.held_max` and `asking.set_aside` all off, nothing is sent. No lock is held
    while it sends. The deadline covers new keys and retries. A try already under way
    can finish after the deadline. The record's lock waits at most `timeout_s`, and
    each key this drain doesn't get to stays owed."""
    from . import settings as own
    from . import telling

    deadline = time.monotonic() + budget_s
    settings = own.load() if settings is None else settings
    if quiet_minutes(settings) <= 0 and held_max(settings) <= 0 and not set_aside_on(settings):
        return []
    api = _comms(comms)
    if api is None or getattr(api, "Fresh", None) is None or not _outside(api):
        return []
    pending = owed(read_journal(env=env))
    written: list[dict] = []
    recheck = _recheck(settings, env, api)

    def check_try() -> None:
        if time.monotonic() >= deadline or not _outside(api) or time.monotonic() >= deadline:
            raise _DrainStopped

    def before_try(told, fields):
        # The teller calls this for each attempt of a held key, including recipient
        # resolution on a retry. Raising leaves the key owed, even during a bulk retry.
        if time.monotonic() >= deadline:
            raise _DrainStopped
        fresh = recheck(told, fields)
        check_try()
        return fresh

    def note(row: dict) -> bool:
        wait_s = min(timeout_s, max(0.0, deadline - time.monotonic()))
        try:
            written.extend(append([row], env=env, wanted=_told, timeout_s=wait_s))
        except Locked:
            return False
        return True

    for row, putter in pending:
        if time.monotonic() >= deadline:
            return written
        refs = list(row["putters"][putter])
        fields = {"batch": row["batch"], "putter": putter, "refs": refs,
                  "reason": row.get("reason"), "released_at": row.get("at")}
        left = _left(row, refs, settings=settings, env=env)
        if not left:
            if not note({"event": TOLD, "batch": row["batch"], "putter": putter,
                         "state": "nothing-left"}):
                return written
            continue
        try:
            check_try()
            told = api.tell(telling.MODULE, telling.SENDER, (TELL_KEY, row["batch"], putter),
                            [putter], words(left, reason=str(row.get("reason") or ""),
                                            released_at=str(row.get("at") or ""),
                                            settings=settings),
                            held=True, steer=False, retry_reserved=True, recheck=before_try,
                            expires="never", fields=fields)
        except _DrainStopped:
            return written
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 - not recorded: the next pass or call tries again
            continue
        if not note({"event": TOLD, "batch": row["batch"], "putter": putter,
                     "state": str(getattr(told, "state", "") or "")}):
            return written
    try:
        check_try()
        api.retry_told(telling.MODULE, prefix=(TELL_KEY,), recheck=before_try)
    except _DrainStopped:
        pass
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - the teller's keys are tried again at the next pass
        pass
    return written


def _send_pending() -> None:
    global _sender
    try:
        while True:
            with _sender_lock:
                if not _send_requests:
                    _sender = None
                    return
                target = next(iter(_send_requests))
                settings, env = _send_requests.pop(target)
            try:
                send_owed(settings=settings, env=env)
            except UnfencedTest:
                raise
            except Exception:  # noqa: BLE001 - the next drain can take the durable work
                _logger.exception("the messages owed for a chat app's questions were not sent")
    finally:
        with _sender_lock:
            if _sender is threading.current_thread():
                _sender = None


def send_later(*, settings, env=None) -> None:
    """Ask one sender thread to drain notices. Requests for the same journal coalesce
    until the sender takes them. A request during a drain gives it another pass."""
    global _sender
    try:
        target = journal_file(env)
        with _sender_lock:
            _send_requests[target] = (settings, env)
            if _sender is None:
                thread = threading.Thread(target=_send_pending, name=_SENDER_THREAD, daemon=True)
                thread.start()
                _sender = thread
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - the next drain can take the durable work
        _logger.exception("could not start the sender for a chat app's questions")


__all__ = ["AT_CALL", "AT_PASS", "AT_PUT", "CACHE", "CACHE_VERSION", "COUNT", "DRAIN_S",
           "INTERFACE", "JOURNAL", "LOAD", "LOCK_S", "LOCK_SHORT_S", "QUIET", "REASONS",
           "RELEASE", "SET_ASIDE", "TELL_KEY", "TOLD", "Hold", "Put", "Read", "SetAside",
           "append", "cache_file", "comms_api", "currents", "ended", "held", "held_max",
           "journal_file", "owed", "quiet_minutes", "read", "read_journal", "release",
           "send_later", "send_owed", "set_aside", "set_aside_on", "spell", "summaries", "timer_on",
           "words"]
