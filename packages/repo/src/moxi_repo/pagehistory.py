"""Read hook history in the page's zone, with counts and folded lines."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta

from moxi import times

from . import _history
from .pieces import EVENTS

_TODAY_LIMIT = 100
_EARLIER_LIMIT = 1000
_ONE_DAY = timedelta(days=1)
_SAME_ACT = {"prepare-commit-msg": "pre-commit", "commit-msg": "pre-commit",
             "applypatch-msg": "pre-applypatch"}


class Calendar:
    """The page's last 30 dates, and the UTC files that touch each date."""

    def __init__(self, now: float):
        self.zone = times.zone()
        self.today = self.day(now)
        self.days = [(self.today - i * _ONE_DAY).isoformat() for i in range(_history.DAYS)]
        self.files: dict[str, list[str]] = defaultdict(list)
        shown = set(self.days)
        for offset in range(-_history.DAYS, 2):
            utc_day = self.today + offset * _ONE_DAY
            start = datetime.combine(utc_day, time.min, UTC).timestamp()
            first = self.day(start)
            last = self.day(start + _ONE_DAY.total_seconds() - 1)
            while first <= last:
                key = first.isoformat()
                if key in shown:
                    self.files[key].append(utc_day.isoformat())
                first += _ONE_DAY

    def day(self, at: float) -> date:
        return datetime.fromtimestamp(at, self.zone).date()


class History:
    """One repo's history, reading each relevant UTC file at most once per request."""

    def __init__(self, common_dir: str, calendar: Calendar, reasons: dict[str, dict[str, str]]):
        self.common_dir = common_dir
        self.calendar = calendar
        self.reasons = reasons
        self.files: dict[str, tuple[dict[str, list[dict]], float | None]] = {}

    def _file(self, utc_day: str) -> tuple[dict[str, list[dict]], float | None]:
        if utc_day not in self.files:
            records, full_at = _history.read_day(self.common_dir, utc_day)
            days: dict[str, list[dict]] = defaultdict(list)
            for record in records:
                at = record["at"]
                event = _text(record.get("event"))
                if isinstance(at, bool) or not math.isfinite(at) or event not in EVENTS:
                    continue
                day = self.calendar.day(at).isoformat()
                days[day].append(record)
            self.files[utc_day] = days, full_at
        return self.files[utc_day]

    def _day(self, day: str) -> tuple[list[dict], float | None]:
        records = []
        full_at = None
        for utc_day in self.calendar.files.get(day, ()):
            days, filled = self._file(utc_day)
            records.extend(days.get(day, ()))
            if filled is not None:
                full_at = filled if full_at is None else max(full_at, filled)
        records.sort(key=lambda record: record["at"], reverse=True)
        return records, full_at

    def _fold(self, records: list[dict]) -> list[dict]:
        groups = {}
        for record in records:
            at, piece, ended, event = (record[key] for key in ("at", "piece", "ended", "event"))
            committer = _history.committer_kept(record.get("committer"))
            file = reason = line = error = None
            if ended == "refused":
                file = _text(record.get("file"))
                line = _text(record.get("line"))
                reason = self.reasons.get(piece, {}).get(_text(record.get("reason")))
                detail = line or " · ".join(word for word in (file, reason) if word)
                key = (piece, ended, committer or _SAME_ACT.get(event, event), detail)
            else:
                error = _history.error_kept(record.get("error"))
                key = (piece, ended, error)
            if key in groups:
                groups[key]["count"] += 1
            else:
                groups[key] = {"at": at, "piece": piece, "ended": ended, "event": event,
                               "committer": committer, "file": file, "reason": reason,
                               "line": line, "error": error, "count": 1}
        return list(groups.values())

    def today(self) -> dict:
        day, *earlier = self.calendar.days
        records, full_at = self._day(day)
        entries = self._fold(records)
        return {"counts": _counts(records), "entries": entries[:_TODAY_LIMIT], "full_at": full_at,
                "more": len(entries) > _TODAY_LIMIT,
                "earlier": any(records or full is not None
                               for records, full in map(self._day, earlier))}

    def earlier(self) -> dict:
        days = []
        remaining = _EARLIER_LIMIT
        more = False
        for day in self.calendar.days[1:]:
            records, full_at = self._day(day)
            if not records and full_at is None:
                continue
            entries = self._fold(records)
            if full_at is not None or remaining:
                days.append({"day": day, "entries": entries[:remaining], "full_at": full_at})
            more |= len(entries) > remaining
            remaining = max(0, remaining - len(entries))
        return {"days": days, "more": more}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _counts(records: list[dict]) -> list[dict]:
    counts = {}
    for record in records:
        piece = record["piece"]
        committer = _history.committer_kept(record.get("committer"))
        key = (piece, committer)
        if key not in counts:
            counts[key] = {"piece": piece, "committer": committer, "refused": 0, "broke": 0,
                           "refused_at": [], "broke_at": []}
        count = counts[key]
        ended = record["ended"]
        count[ended] += 1
        newest = count[f"{ended}_at"]
        if len(newest) < 3:
            newest.append(record["at"])
    return list(counts.values())
