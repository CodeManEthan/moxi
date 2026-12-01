"""Durable round-stall notices and their semantic obligation clocks."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime

from moxi import files

from . import builds, decisions, log, paths, questions, waits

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
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _events(state, stage: str | None) -> list[dict]:
    """The authoritative event inputs applicable to one obligation's scope."""
    if state is None:
        return []
    global_types = ("design.", "flow.", "round.")
    scoped_types = ("build.", "check.", "ci.", "finish.", "verdict.", "wait.")
    found = []
    for event in getattr(state, "history", ()):
        kind = str(event.get("type") or "")
        if kind.startswith(global_types) or (
                kind.startswith(scoped_types) and event.get("stage") == stage):
            found.append(_plain(event))
    return found


def revision(group: dict, state=None, *, seen=None,
             stall_notice_minutes: int | None = None) -> str:
    """A stable revision of one obligation's structured and authoritative inputs.

    Commands and paths used only to present the step are excluded. The current build,
    git, check, queue, typed cause, event and setting inputs remain, so a state change
    starts a new clock even when its rendered words do not change.
    """
    stage = group.get("stage")
    semantic = {key: group.get(key) for key in (
        "step", "stage", "state", "by", "questions", "causes", "waits", "owes",
        "pass", "why", "instead", "changed", "claim", "ci", "queue", "checklist",
        "stepped", "close") if key in group}
    try:
        build = None if state is None or stage is None else builds.current(state, str(stage))
    except AttributeError:
        build = None
    semantic["authoritative"] = {
        "events": _events(state, None if stage is None else str(stage)),
        "build": None if build is None else build.n,
        "seen": _plain(seen),
        "stall_notice_minutes": stall_notice_minutes,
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


def stalled_rows(name: str | None = None, *, env=None) -> list[dict]:
    """Open clocks whose notice threshold was reached, optionally for one round."""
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


def operator_wait(group: dict, state) -> bool:
    """Whether every active cause is durably in the operator's hands."""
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
        else:
            return False
    return True


__all__ = ["CLEARED", "DUE", "RECORD", "SEEN", "SENT", "append", "elapsed", "folded",
           "obligation", "open_rows", "operator_wait", "read", "record_file", "revision",
           "stalled_rows"]
