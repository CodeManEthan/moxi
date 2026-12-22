"""Durable round-stall notices and their semantic obligation clocks."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime

from moxi import files

from . import builds, decisions, flows, log, paths, questions, queue_file, switches, waits
from . import settings as own

RECORD = "notices.jsonl"
SEEN = "seen"
SENT = "sent"
CLEARED = "cleared"
DUE = "due"


def record_file(env=None):
    """The non-rebuildable rounds notice record."""
    return paths.state_dir(env) / RECORD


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


def stalled_rows(name: str | None = None, *, settings=None, env=None) -> list[dict]:
    """Open clocks whose notice threshold was reached, optionally for one round; none
    while `notices.tell_stalls` is false, whatever the record holds. `settings` is what
    `settings.load()` gives, read now when left out."""
    settings = own.load() if settings is None else settings
    if not settings["notices.tell_stalls"]:
        return []
    rows = [row for row in open_rows(env=env) if row.get("due") is not None]
    if name is not None:
        rows = [row for row in rows if row.get("obligation", [None])[0] == name]
    return [{"name": row["obligation"][0], "scope": row["obligation"][1],
             "step": row["obligation"][2], "since": row.get("at"),
             "delivery": [{key: delivery.get(key) for key in
                           ("to", "delivery", "owner", "why", "message_id")}
                          for delivery in ((row.get("sent") or {}).get("delivery")
                                           or [{"to": None, "delivery": "pending",
                                                "owner": True, "why": "",
                                                "message_id": None}])]}
            for row in rows]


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


__all__ = ["CLEARED", "DUE", "RECORD", "SEEN", "SENT", "append", "elapsed", "folded",
           "obligation", "open_rows", "operator_wait", "read", "record_file", "revision",
           "stalled_rows"]
