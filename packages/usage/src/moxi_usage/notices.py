"""The five-minute limit-notice pass and `STATE/usage/notices.json`.

Each pass reads the limits store without a pull. A mark uses room's window-key parser
and mark-over test. A reset uses limits' period and opened rules. The firing is written
under a lock before delivery, so a process that stops after the write never sends that
firing again.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moxi import files, times
from moxi.paths import Layout

from . import limits, settings
from .settings import Notice

MODULE = "usage"
FILE = "notices.json"
LOCK = "notices.lock"
VERSION = 1
KEEP_DAYS = 8
LOCK_WAIT_S = 10.0
DAY_S = 86_400.0
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class NoticeRecordError(ValueError):
    """The notices record is present but cannot be read."""


@dataclass(frozen=True, slots=True)
class Candidate:
    """A firing found in the readings store."""

    reset_at: float
    used_percent: float | None = None


def path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/usage/notices.json`."""
    return Layout(MODULE).state_dir(env) / FILE


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The lock beside the notices record."""
    return Layout(MODULE).state_dir(env) / LOCK


def read_record(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The notices record as it is, or an empty record when it is absent."""
    target = path(env)
    try:
        raw = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _empty()
    except OSError as exc:
        raise NoticeRecordError(f"the notice record cannot be read: {exc}") from exc
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise NoticeRecordError(f"the notice record is not JSON: {exc}") from exc
    if (not isinstance(value, dict) or value.get("v") != VERSION
            or not isinstance(value.get("checks"), list)
            or not isinstance(value.get("firings"), list)):
        raise NoticeRecordError("the notice record has a shape this usage cannot read")
    return value


def _empty() -> dict[str, Any]:
    return {"v": VERSION, "checks": [], "firings": []}


def run(*, dry_run: bool = False, now: float | None = None,
        env: Mapping[str, str] | None = None, say=print) -> int:
    """Run one notice pass. A dry run writes nothing and prints each firing's text."""
    now = time.time() if now is None else float(now)
    current = settings.current(env)
    rows = settings.notices(current)
    default_age = int(current["limits.max_age_s"])
    for row in rows:
        candidate = _candidate(row, now=now, env=env,
                               max_age_s=(default_age if row.max_age_s is None
                                          else row.max_age_s))
        firing = _record(row, candidate, now=now, env=env, dry_run=dry_run)
        if firing is not None and dry_run:
            say(f"would tell {row.harness} {row.window} {row.kind}: {firing['text']}")
    return 0


def _candidate(row: Notice, *, now: float, env: Mapping[str, str] | None,
               max_age_s: int) -> Candidate | None:
    parsed = limits._window_limit(row.window)
    if parsed is None:
        return None
    minutes, limit_id = parsed
    if limit_id is None:
        limit_id = limits.MAIN_LIMIT.get(row.harness)
    if limit_id is None:
        return None
    if row.kind == "mark":
        found = limits.window(row.harness, limit_id, minutes, now=now, env=env)
        if found is None:
            return None
        mark = limits.LimitMark(row.window, percent=row.percent)
        judged = limits._window_room(mark, kind="mark", row=found.row, now=now,
                                     max_age=float(max_age_s), blocked=False,
                                     turns_down=False)
        if judged.state != limits.FRESH or not judged.over:
            return None
        return Candidate(float(judged.resets_at), float(judged.used_percent))
    return _reset_candidate(row, minutes=minutes, limit_id=limit_id, now=now, env=env)


def _reset_candidate(row: Notice, *, minutes: int, limit_id: str, now: float,
                     env: Mapping[str, str] | None) -> Candidate | None:
    loaded = limits._window_readings(row.harness, limit_id, minutes, now=now, env=env)
    if loaded is None:
        return None
    found, _current = loaded
    passed = [reading for reading in found
              if _finite(reading.resets_at) and float(reading.resets_at) <= now]
    if not passed:
        return None
    winner = max(passed, key=lambda reading: (float(reading.resets_at),
                                               reading.observed_at))
    held = limits.period(found, winner)
    if not any(_finite(reading.used_percent) and float(reading.used_percent) > 0
               for reading in held):
        return None
    if limits.opened(found, winner) is None:
        return None
    return Candidate(float(winner.resets_at))


def _finite(value: Any) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value))


def _record(row: Notice, candidate: Candidate | None, *, now: float,
            env: Mapping[str, str] | None, dry_run: bool) -> dict[str, Any] | None:
    """Record a new firing before returning it. A dry run only decides."""
    if dry_run:
        record = read_record(env)
        return _decide(record, row, candidate, now=now, write=False)[0]
    target = path(env)
    with files.lock(lock_path(env), timeout_s=LOCK_WAIT_S):
        record = read_record(env)
        firing, changed = _decide(record, row, candidate, now=now, write=True)
        if changed:
            files.atomic_write(target, json.dumps(record, indent=2, sort_keys=True) + "\n")
        return firing


def _decide(record: dict[str, Any], row: Notice, candidate: Candidate | None, *,
            now: float, write: bool) -> tuple[dict[str, Any] | None, bool]:
    """Decide one row against `record`; mutate it only when `write`."""
    _prune(record, now=now, write=write)
    identity = _identity(row)
    check = next((item for item in record["checks"]
                  if item.get("identity") == identity), None)
    previous = None if check is None else check.get("checked_at")
    changed = False
    if row.kind == "reset" and write:
        if check is None:
            record["checks"].append({"identity": identity, "checked_at": now})
        else:
            check["checked_at"] = now
        changed = True
    if candidate is None:
        return None, changed
    if row.kind == "reset" and (not _finite(previous) or candidate.reset_at <= previous):
        return None, changed
    key = list(_firing_key(row, candidate.reset_at))
    if any(item.get("key") == key for item in record["firings"]):
        return None, changed
    firing = _firing(row, candidate, now=now)
    if write:
        record["firings"].append(firing)
        changed = True
    return firing, changed


def _identity(row: Notice) -> list[Any]:
    return [row.harness, row.window, row.kind, row.percent]


def _firing_key(row: Notice, reset_at: float) -> tuple[str, ...]:
    percent = _whole(row.percent) if row.kind == "mark" else "reset"
    return row.harness, row.window, row.kind, percent, limits.iso(reset_at)


def _firing(row: Notice, candidate: Candidate, *, now: float) -> dict[str, Any]:
    fields = _fields(row, candidate, now=now)
    return {
        "key": list(_firing_key(row, candidate.reset_at)),
        "harness": row.harness,
        "window": row.window,
        "kind": row.kind,
        "percent": row.percent,
        "reset_at": limits.iso(candidate.reset_at),
        "fired_at": limits.iso(now),
        "fired_epoch": now,
        "text": row.text.format_map(fields),
        "copy_text": row.copy_text.format_map(fields),
    }


def _fields(row: Notice, candidate: Candidate, *, now: float) -> dict[str, str]:
    return {
        "harness": row.harness,
        "window": _window_words(row.window),
        "percent": "" if candidate.used_percent is None else _whole(candidate.used_percent),
        "reset": _reset_words(candidate.reset_at, now=now),
        "told": "",
    }


def _whole(value: float | None) -> str:
    return "" if value is None else f"{float(value):.0f}"


def _window_words(window: str) -> str:
    label, _, scope = window.partition(" ")
    if label == "5h":
        words = "5-hour"
    elif label == "7d":
        words = "weekly"
    elif label.endswith("m") and label[:-1].isdigit():
        words = f"{int(label[:-1])}-minute"
    else:
        words = label
    return f"{words} {scope}" if scope else words


def _reset_words(reset_at: float, *, now: float) -> str:
    """A reset in the core's shown zone and clock, led by its weekday."""
    zone = times.zone()
    moment = (datetime.datetime.fromtimestamp(reset_at).astimezone()
              if zone is None else datetime.datetime.fromtimestamp(reset_at, zone))
    return f"{WEEKDAYS[moment.weekday()]} {times.day(reset_at)} {times.clock(reset_at)}"


def _prune(record: dict[str, Any], *, now: float, write: bool) -> None:
    cutoff = now - KEEP_DAYS * DAY_S
    checks = [item for item in record["checks"] if _finite(item.get("checked_at"))
              and item["checked_at"] >= cutoff]
    firings = [item for item in record["firings"] if _finite(item.get("fired_epoch"))
               and item["fired_epoch"] >= cutoff]
    if write:
        record["checks"][:] = checks
        record["firings"][:] = firings


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-usage-notice`: one pass of the limit notices."""
    parser = argparse.ArgumentParser(
        prog="moxi-usage-notice",
        description="Check usage's configured limit notices once.")
    parser.add_argument("--dry-run", action="store_true",
                        help="print what would be told; send and record nothing")
    args = parser.parse_args(argv)
    return run(dry_run=args.dry_run)


__all__ = ["Candidate", "NoticeRecordError", "path", "lock_path", "read_record",
           "run", "main", "KEEP_DAYS"]
