"""The stall record, and the fingerprint of one obligation's inputs.

Stalls are kept in `stalls.jsonl` (`STALLS`): a `free` row, a `told` row, a `sent`
row for each result of telling it, an `ended` row, a `pass`, a `job-held` row, a
`behind` row for an install that is behind, and a `ready` row for a stage that reads
ready with nobody on it. A free row's later `free` row is written only when its step
changes; a `pass` row confirms every open free row it does not list in `unconfirmed`,
and no other kind. The `told` row of a ready list has no `stalls`: the stages it names
are in its `ready`, so no stall is read from it.
`notices.jsonl` (`RECORD`) is an old store: nothing here reads or writes it.
`stalled_rows` gives the stalls that were told and whose free row has not ended.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, is_dataclass, replace
from datetime import UTC, datetime

from moxi import files

from . import builds, decisions, flows, log, paths, questions, queue_file, switches, waits
from . import settings as own

RECORD = "notices.jsonl"
STALLS = "stalls.jsonl"
SEEN = "seen"
SENT = "sent"
CLEARED = "cleared"
DUE = "due"
FREE = "free"
TOLD = "told"
ENDED = "ended"
PASS = "pass"
JOB_HELD = "job-held"
BEHIND = "behind"
READY = "ready"
WHOLE = "whole"
#: A free row no pass has confirmed for this long ends, and a new one starts.
CONFIRM_S = 45 * 60
#: How long a stage's only jobs stay held before the list marks them.
HELD_JOB_S = 3 * 86400
#: How long after one recipient's ready list its next list may go.
READY_LIST_S = 86400


def record_file(env=None):
    """The stall record. The page's change token follows this file."""
    return paths.state_dir(env) / STALLS


def read(*, env=None) -> list[dict]:
    """Every readable record, oldest first, without making a missing file."""
    target = record_file(env)
    if not target.exists():
        return []
    return files.read_records(target)


def append(event: dict, *, env=None, now: float | None = None) -> dict:
    """Append one notice event durably under the record's lock."""
    target = record_file(env)
    target.parent.mkdir(parents=True, exist_ok=True)
    written = {"at": log.stamp(time.time() if now is None else now), **event}
    with files.lock(target.with_name(target.name + ".lock"), timeout_s=60):
        files.append_record(target, written, max_bytes=None, durable=True)
    return written


def obligation(name: str, group: dict) -> tuple[str, str, str]:
    """A group's stable round, scope and step key."""
    return name, str(group.get("stage") or "whole"), str(group.get("step"))


def _plain(value):
    """`value` as deterministic JSON data."""
    if is_dataclass(value):
        return _plain(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (set, frozenset)):
        found = [_plain(item) for item in value]
        return sorted(found, key=lambda item: json.dumps(item, sort_keys=True, default=str))
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _event_numbers(group: dict, state) -> dict[str, list[int]]:
    """Only event revisions that can change this obligation."""
    if state is None:
        return {}
    stage = group.get("stage")
    step = str(group.get("step") or "")
    found: dict[str, list[int]] = {key: [] for key in
                                   ("design", "verdict", "check", "finish", "ci")}
    for event in getattr(state, "history", ()):
        kind = str(event.get("type") or "")
        number = int(event.get("n") or 0)
        event_stage = event.get("stage")
        event_stages = event.get("stages") or ()
        if kind == "design.frozen" or (
                kind == "verdict.recorded" and event.get("kind") == "design"):
            found["design"].append(number)
        elif kind == "verdict.recorded" and (
                (stage is not None and (event_stage == stage or stage in event_stages))
                or (stage is None and event_stage is None and not event_stages)):
            found["verdict"].append(number)
        if kind == "check.ran" and event_stage == stage and (
                step in ("check", "finish") or event.get("step") == step):
            found["check"].append(number)
        if kind == "check.unfinished" and event_stage == stage and (
                step in ("check", "finish")):
            found["check"].append(number)
        if kind == "ci.read" and event_stage == stage and (
                step in ("check", "finish") or event.get("step") == step):
            found["ci"].append(number)
        if kind.startswith("finish.") and (
                event_stage == stage or (stage is None and step in ("ratify", "retro"))):
            found["finish"].append(number)
    return {key: value for key, value in found.items() if value}


def _is_report_step(step: str, seen, state) -> bool:
    """Whether `step` is a user report step, by the round's flow or `seen.reported`."""
    for entry in getattr(state, "steps", ()) or ():
        if entry.get("step") == step and flows.is_user_step(entry):
            return entry.get("does") == flows.REPORT
    return step in (getattr(seen, "reported", None) or {})


def _is_user_step(step: str, state) -> bool:
    """Whether the round's flow has a step of the user's own called `step`."""
    return any(entry.get("step") == step and flows.is_user_step(entry)
               for entry in getattr(state, "steps", ()) or ())


def _seen_inputs(step: str, seen, state=None) -> dict:
    """The git and setting values this step reads from `steps.Seen`."""
    if seen is None:
        return {}
    by_step = {
        "design": (),
        "verify-design": (),
        "questions": (),
        "commission": ("design",),
        "build": ("state", "tip", "head", "clean", "problem"),
        "check": ("state", "head", "clean", "check", "full_check", "ci", "land",
                  "problem"),
        "verify-build": ("state", "head", "since", "drift", "problem"),
        "fix": ("state", "head", "problem"),
        "finish": ("state", "tip", "head", "clean", "check", "full_check", "ci",
                   "since", "drift", "reported", "values", "commands", "target_before",
                   "holds_target", "tree", "check_on", "land", "has_generated_files",
                   "actions", "shares", "private", "problem"),
        "ratify": ("ratify",),
        "retro": ("ratify",),
    }
    # A step of the user's own may be called `fix`: it is told apart before the table.
    if step in by_step and not _is_user_step(step, state):
        return {field: _plain(getattr(seen, field, None)) for field in by_step[step]}
    if _is_report_step(step, seen, state):
        found = {field: _plain(getattr(seen, field, None))
                 for field in ("state", "head", "problem")}
        since, moved = (getattr(seen, "reported", None) or {}).get(step) or (None, None)
        covered = () if moved is None else getattr(moved, "covered", ())
        found["reported"] = _plain((since, covered))
        return found
    fields = ("state", "head", "clean", "values", "commands", "problem")
    return {field: _plain(getattr(seen, field, None)) for field in fields}


def _queue_inputs(name: str, group: dict, build, *, env=None) -> dict | None:
    """The named finish member's queue state, excluding other members' position."""
    if build is None or group.get("step") != "finish" or "queue" not in group:
        return None
    queue = queue_file.read(build.repo, env=env)
    member = queue.member(name, str(group.get("stage")))
    if member is None:
        return {"member": None, "paused": queue.paused,
                "waiting_on": _plain(queue.waiting_on)}
    batch = queue.batch(member.batch) if member.batch else None
    return {
        "member": {"state": member.state, "tip": member.tip, "batch": member.batch},
        "batch": (None if batch is None else
                  {"id": batch.id, "candidate": batch.candidate, "ended": batch.ended,
                   "why": batch.why, "run": _plain(batch.run),
                   "runs": _plain(batch.runs)}),
        "paused": queue.paused,
        "waiting_on": _plain(queue.waiting_on),
    }


def revision(group: dict, state=None, *, name: str = "", seen=None, env=None) -> str:
    """A stable revision of one obligation's structured and authoritative inputs.

    Commands and paths used only to present the step are excluded. The current build,
    git, check, queue, typed cause, event and setting inputs remain, so a state change
    starts a new clock even when its rendered words do not change.
    """
    stage, step = group.get("stage"), str(group.get("step") or "")
    try:
        build = None if state is None or stage is None else builds.current(state, str(stage))
    except AttributeError:
        build = None
    semantic = {
        "step": step,
        "stage": stage,
        "state": group.get("state"),
        "causes": _plain(group.get("causes") or ()),
        "events": _event_numbers(group, state),
        "build": None if build is None else build.n,
        "head": None if seen is None else getattr(seen, "head", None),
        "read": _seen_inputs(step, seen, state),
        "queue": _queue_inputs(name, group, build, env=env),
    }
    raw = json.dumps(semantic, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def folded(*, env=None) -> dict[tuple[str, str, str], dict]:
    """Newest state of each obligation, including its first-seen record."""
    found: dict[tuple[str, str, str], dict] = {}
    for event in read(env=env):
        raw = event.get("obligation")
        if not isinstance(raw, list) or len(raw) != 3:
            continue
        key = tuple(map(str, raw))
        row = found.setdefault(key, {"obligation": list(key)})
        if event.get("event") == SEEN:
            row = {**event, "obligation": list(key), "due": None, "sent": None,
                   "cleared": None}
            found[key] = row
        elif event.get("event") == DUE and event.get("revision") == row.get("revision"):
            row["due"] = event
        elif event.get("event") == SENT and event.get("revision") == row.get("revision"):
            row["sent"] = event
        elif event.get("event") == CLEARED and event.get("revision") == row.get("revision"):
            row["cleared"] = event
    return found


def open_rows(*, env=None) -> list[dict]:
    """The current uncleared stall clocks, oldest first."""
    return [row for row in folded(env=env).values() if row.get("cleared") is None]


@dataclass
class FreeRow:
    """One open free row: `at` is when it started, `confirmed` the last pass that
    found it still free."""

    id: str
    name: str
    scope: str
    step: str
    at: str
    confirmed: str


@dataclass
class ToldRow:
    """One message written before it was sent. `install` is the `behind` row of an
    install notice, which goes to the queue owner with `recipient` as a named copy."""

    id: str
    recipient: str
    owner: bool
    text: str
    stalls: tuple
    key: tuple
    heads_up: str | None
    at: str
    install: str | None = None
    #: The stages a ready list names, each `{"name", "scope", "row", "since"}`, `row`
    #: the id of its `ready` row; empty for any other message.
    ready: tuple = ()


@dataclass
class HeldJob:
    """The first time a pass saw a stage whose only open jobs were held."""

    id: str
    name: str
    scope: str
    at: str


@dataclass
class Behind:
    """One install that is behind, for one owner of its steps (`owner`, empty for
    none): its `prefix` and `host`, the rounds it named when it began, and when."""

    id: str
    prefix: str
    host: str
    owner: str
    rounds: tuple
    at: str


@dataclass
class ReadyRow:
    """One stage that reads ready with nobody on it, since the pass that first found it
    so (`at`)."""

    id: str
    name: str
    scope: str
    at: str


@dataclass
class Book:
    """The stall record folded: open free rows, told messages, sent results, ended
    ids, pass stamps, open job-held rows, open behind rows and open ready rows. `add`
    folds one more event, so a pass keeps the book it read current with what it
    writes."""

    free: dict[str, FreeRow]
    told: dict[str, ToldRow]
    sent: dict[str, list]
    ended: set[str]
    passes: list[str]
    held: dict[str, HeldJob]
    behind: dict[str, Behind]
    ready: dict[str, ReadyRow] = field(default_factory=dict)

    def add(self, event: dict) -> None:
        """Fold `event` in. Events this record does not keep are passed over."""
        kind = event.get("event")
        identity = str(event.get("id") or "")
        at = str(event.get("at") or "")
        if kind == ENDED and event.get("id"):
            self.ended.add(identity)
            self.free.pop(identity, None)
            self.held.pop(identity, None)
            self.behind.pop(identity, None)
            self.ready.pop(identity, None)
        elif kind == FREE and identity and identity not in self.ended:
            row = self.free.get(identity)
            if row is None:
                self.free[identity] = FreeRow(
                    identity, str(event.get("name") or ""),
                    str(event.get("scope") or WHOLE), str(event.get("step") or ""),
                    at, str(event.get("confirmed") or at))
            else:
                self.free[identity] = FreeRow(
                    identity, row.name, row.scope,
                    str(event.get("step") or row.step), row.at,
                    str(event.get("confirmed") or row.confirmed))
        elif kind == TOLD and identity:
            self.told[identity] = told_row(event)
        elif kind == SENT and event.get("told"):
            self.sent[str(event["told"])] = list(event.get("delivery") or [])
        elif kind == PASS and at:
            self.passes.append(at)
            left = event.get("unconfirmed")
            if isinstance(left, list):
                skipped = {str(one) for one in left}
                for one, row in self.free.items():
                    if one not in skipped:
                        self.free[one] = replace(row, confirmed=at)
        elif kind == JOB_HELD and identity and identity not in self.ended:
            if identity not in self.held:
                self.held[identity] = HeldJob(
                    identity, str(event.get("name") or ""),
                    str(event.get("scope") or ""), at)
        elif kind == BEHIND and identity and identity not in self.ended:
            if identity not in self.behind:
                rounds = event.get("rounds")
                self.behind[identity] = Behind(
                    identity, str(event.get("prefix") or ""), str(event.get("host") or ""),
                    str(event.get("owner") or ""),
                    tuple(str(one) for one in rounds) if isinstance(rounds, list) else (),
                    at)
        elif kind == READY and identity and identity not in self.ended:
            if identity not in self.ready:
                self.ready[identity] = ReadyRow(
                    identity, str(event.get("name") or ""), str(event.get("scope") or ""),
                    at)


def _stalls_of(event: dict) -> tuple:
    raw = event.get("stalls")
    if not isinstance(raw, list):
        return ()
    found = []
    for one in raw:
        if not isinstance(one, dict) or not one.get("free"):
            continue
        found.append({"name": str(one.get("name") or ""),
                      "scope": str(one.get("scope") or WHOLE),
                      "step": str(one.get("step") or ""),
                      "free": str(one["free"]),
                      "since": str(one.get("since") or "")})
    return tuple(found)


def _ready_of(event: dict) -> tuple:
    raw = event.get("ready")
    if not isinstance(raw, list):
        return ()
    return tuple({"name": str(one.get("name") or ""), "scope": str(one.get("scope") or ""),
                  "row": str(one.get("row") or ""), "since": str(one.get("since") or "")}
                 for one in raw if isinstance(one, dict) and one.get("name")
                 and one.get("scope"))


def told_row(event: dict) -> ToldRow:
    """A `told` event as the book keeps it."""
    key = event.get("key")
    install = event.get("install")
    return ToldRow(
        str(event.get("id") or ""), str(event.get("recipient") or ""),
        bool(event.get("owner")), str(event.get("text") or ""), _stalls_of(event),
        tuple(key) if isinstance(key, list) else (),
        event.get("heads_up") if isinstance(event.get("heads_up"), str) else None,
        str(event.get("at") or ""), str(install) if install else None, _ready_of(event))


def book(*, env=None) -> Book:
    """The stall record folded, oldest first. Events this record does not keep are
    passed over."""
    found = Book({}, {}, {}, set(), [], {}, {}, {})
    for event in read(env=env):
        found.add(event)
    return found


def _delivery(rows: list[dict]) -> list[dict]:
    """Delivery rows with the fields `next`, the list and the page read, one per
    recipient."""
    found = []
    seen = set()
    for one in rows:
        if not isinstance(one, dict):
            continue
        who = one.get("to")
        if who in seen:
            continue
        seen.add(who)
        found.append({key: one.get(key) for key in
                      ("to", "delivery", "owner", "why", "message_id")})
    return found or [{"to": None, "delivery": "pending", "owner": True, "why": "",
                      "message_id": None}]


def stalled_rows(name: str | None = None, *, settings=None, env=None,
                 folded: Book | None = None) -> list[dict]:
    """Stalls that were told and whose free row has not ended, optionally for one
    round; none while `notices.tell_stalls` is false, whatever the record holds.
    `settings` is what `settings.load()` gives, read now when left out. `folded` is the
    record already folded, read now when left out. Each row has `name`, `scope`,
    `step`, `since` (the free row's time) and `delivery`."""
    settings = own.load() if settings is None else settings
    if not settings["notices.tell_stalls"]:
        return []
    folded = book(env=env) if folded is None else folded
    by_free: dict[str, dict] = {}
    for told in folded.told.values():
        delivery = _delivery(folded.sent.get(told.id) or [
            {"to": told.recipient or None, "delivery": "pending", "owner": told.owner,
             "why": "", "message_id": None}])
        for stall in told.stalls:
            row = folded.free.get(stall["free"])
            if row is None:
                continue
            if name is not None and row.name != name:
                continue
            kept = by_free.get(row.id)
            if kept is None:
                by_free[row.id] = {"name": row.name, "scope": row.scope, "step": row.step,
                                   "since": row.at, "delivery": list(delivery)}
            else:
                have = {one["to"] for one in kept["delivery"]}
                kept["delivery"].extend(one for one in delivery if one["to"] not in have)
                kept["step"] = row.step
    return sorted(by_free.values(), key=lambda one: (one["since"], one["name"], one["scope"]))


def held_job_rows(name: str | None = None, *, now: str, settings=None,
                  env=None, folded: Book | None = None) -> list[dict]:
    """Stages whose only jobs have been held since a time `HELD_JOB_S` before `now`.
    None while `notices.tell_stalls` is false. `now` is the instant the list is
    computed, an event stamp. `folded` is the record already folded, read now when
    left out."""
    settings = own.load() if settings is None else settings
    if not settings["notices.tell_stalls"]:
        return []
    found = []
    for row in (book(env=env) if folded is None else folded).held.values():
        if name is not None and row.name != name:
            continue
        if elapsed(row.at, _instant(now) or 0) < HELD_JOB_S:
            continue
        found.append({"name": row.name, "scope": row.scope, "since": row.at})
    return sorted(found, key=lambda one: (one["since"], one["name"], one["scope"]))


def ready_stage_rows(name: str | None = None, *, now: str, settings=None, env=None,
                     folded: Book | None = None) -> list[dict]:
    """Stages that have read ready, with nobody on them, for `ready_notice_days` of
    their round's project by `now`, an event stamp; at 0 days every such stage. None
    while `notices.tell_stalls` is false. The rows are the last pass's: `folded` is the
    record already folded, read now when left out. Each row has `name`, `scope` and
    `since`, the time its `ready` row began."""
    settings = own.load() if settings is None else settings
    if not settings["notices.tell_stalls"]:
        return []
    instant = _instant(now) or 0
    found = []
    for row in (book(env=env) if folded is None else folded).ready.values():
        if name is not None and row.name != name:
            continue
        days = own.round_setting(settings, row.name.split("/", 1)[0], "ready_notice_days")
        if elapsed(row.at, instant) < int(days) * 86400:
            continue
        found.append({"name": row.name, "scope": row.scope, "since": row.at})
    return sorted(found, key=lambda one: (one["since"], one["name"], one["scope"]))


def _instant(stamp: str | None) -> float | None:
    """`stamp` as seconds since the epoch, or None when it is not a time."""
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def elapsed(first_at: str, now: float) -> float:
    """Seconds between a record timestamp and `now`; zero for an unreadable stamp."""
    try:
        return max(0.0, now - datetime.fromisoformat(first_at.replace("Z", "+00:00"))
                   .astimezone(UTC).timestamp())
    except (AttributeError, TypeError, ValueError):
        return 0.0


def operator_wait(group: dict, state, *, core: switches.Core | None = None) -> bool:
    """Whether every active cause is durably in the operator's hands. A `switch` cause
    (`id` an `N<n>`) is when its open step is the operator's or waits on the operator's
    answer (`switches.owed_by`, which reads the core through `core`)."""
    causes = list(group.get("causes") or ())
    if not causes:
        return False
    for cause in causes:
        kind, key = cause.get("kind"), str(cause.get("id") or "")
        if kind == "question":
            question = questions.find(state, key)
            if question is None or questions.current(question, state) != questions.OPEN:
                return False
        elif kind == "decision":
            setting = str(cause.get("ratify") or "majors")
            if key not in {one.key for one in decisions.to_rule(state, setting)}:
                return False
        elif kind == "wait":
            if ".M" in key or key not in {one.key for one in waits.open_of(state)}:
                return False
        elif kind == "switch":
            one = switches.find(state, key)
            if (one is None or one.kind == switches.INSTALL
                    or switches.owed_by(one, core) not in (
                        switches.OPERATOR, switches.ANSWER_OWED)):
                return False
        else:
            return False
    return True


__all__ = [
    "BEHIND",
    "Behind",
    "Book",
    "CLEARED",
    "CONFIRM_S",
    "DUE",
    "ENDED",
    "FREE",
    "FreeRow",
    "HELD_JOB_S",
    "HeldJob",
    "JOB_HELD",
    "PASS",
    "READY",
    "READY_LIST_S",
    "ReadyRow",
    "RECORD",
    "SEEN",
    "SENT",
    "STALLS",
    "TOLD",
    "ToldRow",
    "WHOLE",
    "append",
    "book",
    "elapsed",
    "folded",
    "held_job_rows",
    "obligation",
    "open_rows",
    "operator_wait",
    "read",
    "ready_stage_rows",
    "record_file",
    "revision",
    "stalled_rows",
    "told_row",
]
