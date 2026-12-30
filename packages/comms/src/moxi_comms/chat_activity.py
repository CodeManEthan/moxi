"""The record of a chat's calls and of the mail they handed it: when each connector
identity's calls started and ended, and which messages' text a tool's answer or an
accepted ring carried into its chat (a receipt).

The connector's provider writes it; `api.chat_activity` reads it (`read`). It holds ids,
names and times, never a message's text. Nothing here imports the connector's host, so
the read works where the host isn't installed.

**The file.** `chat-activity/activity.json` in comms' state folder, one JSON object
written whole under its lock file, `activity.json.lock` beside it (`moxi.files.lock`, after
an in-process gate, then `moxi.files.atomic_write`). Nothing else is held while it is
held, and a write holds it only for one read and one write of the file:

* `seq`, the last event's sequence number, and `at`, its time (Unix seconds). Every event
  takes the next number, and a time no earlier than the one before it, so two events of
  one instant are still ordered;
* `calls`, the calls in flight by request id: `identity`, `tool`, `generation`, `start`
  and `start_seq`;
* `completed`, each identity's latest completed call: `request`, `tool`, `start`,
  `start_seq`, `end` and `seq`, and `dead` for a call whose process died in it;
* `last_started`, each identity's completed call that started last (the highest
  `start_seq`), in the same form. Calls of one identity can overlap, so an older call that
  ends later takes `completed` but not this: a call that started after a receipt and has
  completed stays to be seen. A record written before this field reads it from
  `completed`;
* `latest`, each identity's latest receipt;
* `receipts`, the newest receipts, at most `RECEIPTS_MAX` and none older than
  `RECEIPT_KEEP_DAYS`: each `identity`, `by` (`answer`, a tool's answer, or `ring`), `digest`,
  `ids`, `at` and `seq`.

**Generations.** Each process that writes a call takes, once, the lock of a file named for
its generation, a random name, in `chat-activity/generations/`, and holds it for its life
(`generation`); each call it starts carries that name. A call whose generation's lock
nobody holds (`moxi.files.lock_held`) is dead: its process ended in the call. A read takes
it as ended when it started, and the next write moves it to `completed` so.

Each write, once the record's lock is let go, removes the file of every generation that
has no call in the record and whose lock it can take at once, so the folder holds about
one file for each process that runs, whether the others ended normally or died. A file is
removed only while the write holds its lock, so a process that holds it keeps it; a
process that has just made its file and finds it gone once it holds the lock takes a new
name (`generation`). A removal that fails (on Windows, a file another process has open) is
no error and is tried again by a later write.

A write that fails (the file can't be written, or its lock isn't free within
`LOCK_WAIT_S`) is logged and answers None or False; a receipt that wasn't written stays
unwritten and is never made up later.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import secrets as _random
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from . import paths

log = logging.getLogger("comms.chat_activity")

#: The record's folder in comms' state folder, its file and the generations' folder.
DIR_NAME = "chat-activity"
FILE = "activity.json"
GENERATIONS = "generations"
#: The version of the record this comms writes and reads.
VERSION = 1
#: The most receipts kept, and how long one is kept, in days.
RECEIPTS_MAX = 1000
RECEIPT_KEEP_DAYS = 14
#: How many names a process tries for its generation before it gives up.
GENERATION_TRIES = 5
#: The longest a write waits for the record's lock, in seconds.
LOCK_WAIT_S = 2.0
#: What carried a receipt's text: a tool's answer, or an accepted ring.
BY_ANSWER = "answer"
BY_RING = "ring"
_DAY_S = 86400.0

# One writer at a time in this process, before the file's lock.
_gate = threading.Lock()
# This process's generation in each record's folder: its name and the hold of its lock,
# taken once.
_generation_gate = threading.Lock()
_generations: dict[str, tuple[str, ExitStack]] = {}


def activity_dir(env=None) -> Path:
    """The record's folder."""
    return paths.state_dir(env) / DIR_NAME


def record_path(env=None) -> Path:
    """The record's file."""
    return activity_dir(env) / FILE


def generation_path(name: str, env=None) -> Path:
    """The lock file of generation `name`."""
    return activity_dir(env) / GENERATIONS / f"{name}.lock"


def generation(env=None) -> str:
    """This process's generation: on the first call for a record's folder, a new name
    whose lock file this process takes and holds until it ends. A name whose lock another
    process holds at that instant, or whose file a write removed before the lock was
    taken, is given up for a new one, at most `GENERATION_TRIES` names. Raises `OSError`
    when the file can't be made or locked."""
    where = str(activity_dir(env))
    with _generation_gate:
        if where not in _generations:
            _generations[where] = _take_generation(env)
            if len(_generations) == 1:
                # Let it go while the interpreter still can, as the process ends.
                atexit.register(_forget_generations)
        return _generations[where][0]


def _take_generation(env) -> tuple[str, ExitStack]:
    for _ in range(GENERATION_TRIES):
        name = _random.token_hex(8)
        path = generation_path(name, env)
        files.private_dir(path.parent)
        stack = ExitStack()
        try:
            stack.enter_context(files.lock(path, timeout_s=0))
        except files.LockTimeout:
            continue
        if path.exists():
            return name, stack
        # A write removed the file between its making and the lock: the lock holds a
        # file no one else can find.
        stack.close()
    raise OSError(f"no generation could be taken in {path.parent}")


def _forget_generations() -> None:
    """Let this process's generations go, as a process that died would: for a test."""
    with _generation_gate:
        for _name, stack in _generations.values():
            stack.close()
        _generations.clear()


def is_alive(name: str, env=None) -> bool:
    """Whether a live process holds generation `name`'s lock."""
    try:
        return files.lock_held(generation_path(str(name), env))
    except OSError:
        return True


# --------------------------------------------------------------------------- the file

def _empty() -> dict:
    return {"v": VERSION, "seq": 0, "at": 0.0, "calls": {}, "completed": {},
            "last_started": {}, "latest": {}, "receipts": []}


def _parse(raw: bytes | None) -> dict:
    """The record as stored, or an empty one for a missing, unreadable or newer file."""
    if not raw:
        return _empty()
    try:
        doc = json.loads(raw)
    except ValueError:
        return _empty()
    if not isinstance(doc, dict) or doc.get("v") != VERSION:
        return _empty()
    out = _empty()
    for field in ("calls", "completed", "last_started", "latest"):
        if isinstance(doc.get(field), dict):
            out[field] = {str(k): v for k, v in doc[field].items() if isinstance(v, dict)}
    # A record written before `last_started`: each completed call is the best known.
    for identity, row in out["completed"].items():
        if _started_later(out["last_started"].get(identity), row):
            out["last_started"][identity] = row
    if isinstance(doc.get("receipts"), list):
        out["receipts"] = [r for r in doc["receipts"] if isinstance(r, dict)]
    for field in ("seq", "at"):
        value = doc.get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[field] = value
    out["seq"] = int(out["seq"])
    return out


def _load(env=None) -> dict:
    """The record, its read retried while another process's replace refuses it on
    Windows (`files.windows_retry`); an error that lasts is raised."""
    path = record_path(env)
    try:
        return _parse(files.windows_retry(path.read_bytes))
    except FileNotFoundError:
        return _empty()


def _tick(doc: dict, clock: Callable[[], float]) -> tuple[int, float]:
    """The next event's sequence number and time, kept in `doc`."""
    doc["seq"] = int(doc["seq"]) + 1
    doc["at"] = max(float(clock()), float(doc["at"]))
    return doc["seq"], doc["at"]


def _ended_dead(call: dict) -> dict:
    """A dead call as a completed one: ended when it started."""
    return {"request": call.get("request"), "tool": call.get("tool"),
            "start": call.get("start"), "start_seq": call.get("start_seq"),
            "end": call.get("start"), "seq": call.get("start_seq"), "dead": True}


def _later(old: dict | None, new: dict) -> bool:
    return old is None or int(new.get("seq") or 0) > int(old.get("seq") or 0)


def _started_later(old: dict | None, new: dict) -> bool:
    return old is None or int(new.get("start_seq") or 0) > int(old.get("start_seq") or 0)


def _complete(doc: dict, identity: str, row: dict) -> None:
    """Keep the completed call `row` as `identity`'s latest ended and latest started,
    where it is either."""
    if _later(doc["completed"].get(identity), row):
        doc["completed"][identity] = row
    if _started_later(doc["last_started"].get(identity), row):
        doc["last_started"][identity] = row


def _clear_dead(doc: dict, env) -> None:
    """Move every dead call to its identity's completed calls, as ended when it
    started."""
    alive: dict[str, bool] = {}
    for request, call in list(doc["calls"].items()):
        gen = str(call.get("generation") or "")
        if gen not in alive:
            alive[gen] = is_alive(gen, env)
        if alive[gen]:
            continue
        del doc["calls"][request]
        _complete(doc, str(call.get("identity") or ""),
                  _ended_dead({**call, "request": request}))


def _idle_generations(doc: dict, env) -> list[Path]:
    """The generation files in the record's folder that no call in `doc` names and that
    are not this process's own."""
    generations_dir = activity_dir(env) / GENERATIONS
    try:
        found = list(generations_dir.glob("*.lock"))
    except OSError:
        return []
    busy = {str(call.get("generation") or "") for call in doc["calls"].values()}
    with _generation_gate:
        mine = {name for name, _stack in _generations.values()}
    return sorted(p for p in found if p.stem not in busy and p.stem not in mine)


def _remove_idle(paths: Iterable[Path]) -> None:
    """Remove each generation file whose lock this process can take at once, while it
    holds it; one held by a live process stays. A failure is left for a later write."""
    for path in paths:
        try:
            if files.lock_held(path):
                continue
            with files.lock(path, timeout_s=0):
                try:
                    os.unlink(path)
                    continue
                except FileNotFoundError:
                    continue
                except OSError:
                    pass
            # On Windows a file held open can't be removed, this hold's own included;
            # once let go, the removal fails again if anyone else has it open.
            os.unlink(path)
        except (OSError, RuntimeError, files.LockTimeout):
            continue


def _trim(doc: dict, now: float) -> None:
    keep_from = now - RECEIPT_KEEP_DAYS * _DAY_S
    receipts = [r for r in doc["receipts"] if float(r.get("at") or 0) >= keep_from]
    doc["receipts"] = receipts[-RECEIPTS_MAX:]


def _write(change: Callable[[dict], object], *, env=None) -> object:
    """Change the record under its lock with `change(doc)`, clearing dead calls first,
    and return what `change` returned. Raises `OSError` or `files.LockTimeout`."""
    path = record_path(env)
    files.private_dir(path.parent)
    with _gate, files.lock(path.with_name(path.name + ".lock"), timeout_s=LOCK_WAIT_S):
        doc = _load(env)
        _clear_dead(doc, env)
        got = change(doc)
        _trim(doc, float(doc["at"]))
        files.atomic_write(path, json.dumps(doc, separators=(",", ":")))
        idle = _idle_generations(doc, env)
    _remove_idle(idle)
    return got


# --------------------------------------------------------------------------- writes

def call_started(identity: str, tool: str, *, env=None,
                 clock: Callable[[], float] = time.time) -> str | None:
    """Write the start of a call of `tool` acting for `identity`, and return its request
    id, which `call_ended` takes; None, logged, when it couldn't be written."""
    request = _random.token_hex(8)
    try:
        gen = generation(env)

        def start(doc: dict) -> None:
            seq, at = _tick(doc, clock)
            doc["calls"][request] = {"identity": str(identity), "tool": str(tool),
                                     "generation": gen, "start": at, "start_seq": seq}

        _write(start, env=env)
    except (OSError, files.LockTimeout) as exc:
        log.warning("the start of a %s call for %s couldn't be recorded: %s", tool,
                    identity, exc)
        return None
    return request


def call_ended(request: str | None, *, env=None,
               clock: Callable[[], float] = time.time) -> Call | None:
    """Write the end of the call `call_started` answered `request` for: it becomes its
    identity's latest completed call, which this returns, and its latest started one
    unless a call that started after it has already completed. None, logged, when it couldn't
    be written, and for a request the record no longer holds."""
    if request is None:
        return None

    def end(doc: dict) -> Call | None:
        call = doc["calls"].pop(request, None)
        if call is None:
            return None
        seq, at = _tick(doc, clock)
        identity = str(call.get("identity") or "")
        row = {"request": request, "tool": call.get("tool"), "start": call.get("start"),
               "start_seq": call.get("start_seq"), "end": at, "seq": seq}
        _complete(doc, identity, row)
        return _call(identity, row)

    try:
        return _write(end, env=env)
    except (OSError, files.LockTimeout) as exc:
        log.warning("the end of call %s couldn't be recorded: %s", request, exc)
        return None


def received(identity: str, digest, ids: Iterable, *, by: str, env=None,
             clock: Callable[[], float] = time.time) -> bool:
    """Write a receipt: the text of the messages `ids`, in digest `digest`, was handed to
    `identity`'s chat `by` a tool's answer (`BY_ANSWER`) or an accepted ring (`BY_RING`).
    False when there were no ids, and, logged, when it couldn't be written: that receipt
    then never exists."""
    ids = sorted({str(i) for i in ids})
    if not ids:
        return False

    def receive(doc: dict) -> None:
        seq, at = _tick(doc, clock)
        receipt = {"identity": str(identity), "by": str(by),
                   "digest": None if digest is None else str(digest), "ids": ids,
                   "at": at, "seq": seq}
        doc["receipts"].append(receipt)
        doc["latest"][str(identity)] = receipt

    try:
        _write(receive, env=env)
    except (OSError, files.LockTimeout) as exc:
        log.warning("the receipt of %d messages for %s couldn't be recorded, so none "
                    "is kept: %s", len(ids), identity, exc)
        return False
    return True


# --------------------------------------------------------------------------- the read

@dataclass(frozen=True)
class Call:
    """One call: the identity it acted for, its tool, its request id, when it started
    and its sequence number then; once ended, when and its sequence number then. A
    `dead` call's process ended in it: it reads as ended when it started."""

    identity: str
    tool: str
    request: str
    start: float
    start_seq: int
    end: float | None = None
    seq: int | None = None
    dead: bool = False


@dataclass(frozen=True)
class Receipt:
    """The text of the messages `ids` was handed to `identity`'s chat at `at`, the
    record's event `seq`, by a tool's answer or a ring (`by`), in digest `digest`."""

    identity: str
    by: str
    digest: str | None
    ids: tuple[str, ...]
    at: float
    seq: int


@dataclass(frozen=True)
class Snapshot:
    """The record as one read saw it: the time of the read (`now`), the last sequence
    number (`seq`), the calls in flight (`live`), each identity's latest completed call
    (`completed`), its completed call that started last (`last_started`), which differs
    from `completed` when an older call ended later, and its latest receipt (`latest`),
    and the kept receipts that name one of the ids asked for (`receipts`), oldest
    first."""

    now: float
    seq: int
    live: tuple[Call, ...]
    completed: Mapping[str, Call]
    latest: Mapping[str, Receipt]
    receipts: tuple[Receipt, ...]
    last_started: Mapping[str, Call]


def _number(value, default=0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


def _call(identity: str, row: Mapping) -> Call:
    end = row.get("end")
    seq = row.get("seq")
    return Call(identity=identity, tool=str(row.get("tool") or ""),
                request=str(row.get("request") or ""), start=_number(row.get("start")),
                start_seq=int(_number(row.get("start_seq"))),
                end=None if end is None else _number(end),
                seq=None if seq is None else int(_number(seq)),
                dead=row.get("dead") is True)


def _receipt(row: Mapping) -> Receipt:
    digest = row.get("digest")
    return Receipt(identity=str(row.get("identity") or ""), by=str(row.get("by") or ""),
                   digest=None if digest is None else str(digest),
                   ids=tuple(str(i) for i in row.get("ids") or ()),
                   at=_number(row.get("at")), seq=int(_number(row.get("seq"))))


def read(ids: Iterable = (), *, env=None, clock: Callable[[], float] = time.time
         ) -> Snapshot:
    """The record now, read without its lock, a call whose process died taken as ended
    when it started. `ids` picks the receipts returned. Writes nothing; raises `OSError`
    when the file exists and can't be read."""
    now = float(clock())
    doc = _load(env)
    completed = {identity: _call(identity, row) for identity, row in doc["completed"].items()}
    last_started = {identity: _call(identity, row)
                    for identity, row in doc["last_started"].items()}
    live = []
    alive: dict[str, bool] = {}
    for request, row in doc["calls"].items():
        gen = str(row.get("generation") or "")
        if gen not in alive:
            alive[gen] = is_alive(gen, env)
        identity = str(row.get("identity") or "")
        if alive[gen]:
            live.append(_call(identity, {**row, "request": request, "end": None,
                                         "seq": None}))
            continue
        ended = _ended_dead({**row, "request": request})
        if _later(doc["completed"].get(identity), ended):
            completed[identity] = _call(identity, ended)
        if _started_later(doc["last_started"].get(identity), ended):
            last_started[identity] = _call(identity, ended)
    wanted = {str(i) for i in ids}
    receipts = tuple(_receipt(r) for r in doc["receipts"]
                     if wanted.intersection(str(i) for i in r.get("ids") or ()))
    live.sort(key=lambda c: c.start_seq)
    return Snapshot(now=now, seq=int(doc["seq"]), live=tuple(live), completed=completed,
                    latest={identity: _receipt(row)
                            for identity, row in doc["latest"].items()},
                    receipts=receipts, last_started=last_started)


__all__ = [
    "BY_ANSWER",
    "BY_RING",
    "Call",
    "DIR_NAME",
    "FILE",
    "GENERATIONS",
    "GENERATION_TRIES",
    "LOCK_WAIT_S",
    "RECEIPTS_MAX",
    "RECEIPT_KEEP_DAYS",
    "Receipt",
    "Snapshot",
    "activity_dir",
    "call_ended",
    "call_started",
    "generation",
    "generation_path",
    "is_alive",
    "read",
    "received",
    "record_path",
]
