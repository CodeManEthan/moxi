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
import secrets
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from . import folders, log, paths, pointers, questions
from . import state as states
from .errors import NoLog, RoundsError, UnfencedTest

#: The record of the holds let go, under rounds' state folder.
JOURNAL = "app-holds.jsonl"
#: What the held set reads of each log, under rounds' cache folder.
CACHE = "app-holds-cache.json"
#: The cache's format; a cache of another is read as none.
CACHE_VERSION = 1
#: A row of the record that lets holds go.
RELEASE = "release"
#: The reasons a hold is let go: the app's quiet spell, the count past the most held,
#: and the operator's word to set the question aside.
QUIET = "quiet"
COUNT = "count"
SET_ASIDE = "set-aside"
REASONS = (QUIET, COUNT, SET_ASIDE)
#: How long an append waits for the record's lock, in seconds.
LOCK_S = 30.0
#: The record's lock within this process: the connector's callbacks after two calls can
#: run in two threads at once, and the file lock is not re-entrant.
_APPENDING = threading.Lock()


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


def append(rows: Iterable[dict], *, env=None, now: float | None = None,
           wanted=None) -> list[dict]:
    """Append `rows` durably under the record's lock, each stamped with its time and a
    batch id, and return what was written. `wanted(journal, row)`, when given, is asked
    of each row with the record as it stands under the lock, and the row is written only
    when it answers true (or a changed row, which is written in its place). The lock is
    held for the record alone: no question state is read under it."""
    target = journal_file(env)
    target.parent.mkdir(parents=True, exist_ok=True)
    stamp = log.stamp(time.time() if now is None else now)
    written: list[dict] = []
    with _APPENDING, files.lock(target.with_name(target.name + ".lock"),
                                timeout_s=LOCK_S):
        journal = read_journal(env=env) if wanted is not None else []
        for row in rows:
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
    not ended) and the other record of a move."""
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
        found[question.id] = {"open": holdable,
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
    """The held set as one read found it: each hold, keyed by `(ref, identity)`, and
    what each question's current record says (`open`, by ref)."""

    holds: Mapping[tuple[str, str], Hold]
    open: Mapping[str, bool]


def _current(ref: str, moves: Mapping[str, str]) -> str:
    seen = {ref}
    while ref in moves:
        ref = moves[ref]
        if ref in seen:
            break
        seen.add(ref)
    return ref


def read(identities: Iterable[str], *, settings=None, env=None,
         journal: list[dict] | None = None) -> Read:
    """The questions `identities` hold now (see the module's text). `journal` is the
    record as already read; read now when left out."""
    wanted = {str(one) for one in identities}
    logs = summaries(settings=settings, env=env)
    moves: dict[str, str] = {}
    status: dict[str, bool] = {}
    for one in logs:
        for qid, question in one["questions"].items():
            ref = f"{one['holder']}:{qid}"
            status[ref] = bool(question.get("open"))
            if question.get("other"):
                moves[ref] = str(question["other"])
    gone = ended(read_journal(env=env) if journal is None else journal)
    grouped: dict[tuple[str, str], list[Put]] = {}
    for one in logs:
        for raw in one["puts"]:
            put = Put(holder=one["holder"], question=raw["id"], n=int(raw["n"]),
                      record=raw["record"], to=tuple(raw["to"]), by=raw["by"],
                      at=raw["at"])
            ref = _current(f"{put.holder}:{put.question}", moves)
            if not status.get(ref, False):
                continue
            for identity in dict.fromkeys(put.to):
                if identity in wanted and (put.key, identity) not in gone:
                    grouped.setdefault((ref, identity), []).append(put)
    holds = {key: Hold(ref=key[0], identity=key[1],
                       puts=tuple(sorted(puts, key=lambda put: (put.at, put.holder, put.n))))
             for key, puts in grouped.items()}
    return Read(holds=holds, open=status)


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
         **more) -> dict:
    """One release row: the holds `chosen` let go, with the batch each putter is owed."""
    items: dict[str, dict] = {}
    batches: dict[str, list[str]] = {}
    for hold in chosen:
        item = items.setdefault(hold.ref, {"ref": hold.ref, "ends": {}, "putters": []})
        item["ends"].setdefault(hold.identity, []).extend(put.key for put in hold.puts)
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
                rows.append(_row(QUIET, identity, chosen, spell_id=spell_id))
                listed = [hold for hold in listed if hold not in chosen]
        if most > 0 and len(listed) > most:
            eligible = [hold for hold in listed if _seen_by_a_later_call(hold, activity)]
            chosen = eligible[:len(listed) - most]
            if chosen:
                rows.append(_row(COUNT, identity, chosen))
    return rows


def _still_wanted(journal: list[dict], row: dict) -> dict | None:
    """`row` as it may still be written beside `journal`: without the puts a row there
    already let go, and nothing for a spell already released."""
    if row.get("spell") is not None and any(
            one.get("event") == RELEASE and one.get("spell") == row["spell"]
            for one in journal):
        return None
    gone = ended(journal)
    items = []
    for item in row["items"]:
        ends = {identity: [key for key in keys if (key, identity) not in gone]
                for identity, keys in item["ends"].items()}
        ends = {identity: keys for identity, keys in ends.items() if keys}
        if ends:
            items.append({**item, "ends": ends})
    if not items:
        return None
    if len(items) == len(row["items"]):
        return row
    kept_refs = {item["ref"] for item in items}
    putters = {putter: [ref for ref in refs if ref in kept_refs]
               for putter, refs in row["putters"].items()}
    return {**row, "items": items,
            "putters": {putter: refs for putter, refs in putters.items() if refs}}


def release(*, at: str, settings=None, env=None, comms=LOAD) -> list[dict]:
    """Let go of the holds that may go now, and return the rows written. `at` says where
    this runs: `AT_PASS`, the notice pass, checks the quiet spell (only while
    `notices.timer` is on) and the count; `AT_PUT` and `AT_CALL` check the count only. A
    release writes its row and the batch each putter is owed in one append and sends
    nothing. Nothing is let go without comms' record of the chat's calls and receipts
    (comms older than `INTERFACE`, or none), and nothing while both
    `notices.chat_quiet_minutes` and `asking.held_max` are 0."""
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
    rows = _plan(found, activity, settings=settings, quiet=quiet)
    if not rows:
        return []
    return append(rows, env=env, wanted=_still_wanted)


__all__ = ["AT_CALL", "AT_PASS", "AT_PUT", "CACHE", "CACHE_VERSION", "COUNT", "INTERFACE",
           "JOURNAL", "LOAD", "LOCK_S", "QUIET", "REASONS", "RELEASE", "SET_ASIDE", "Hold",
           "Put", "Read", "append", "cache_file", "comms_api", "ended", "held", "held_max",
           "journal_file", "quiet_minutes", "read", "read_journal", "release", "spell",
           "summaries", "timer_on"]
