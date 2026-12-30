"""Replay reports by event time and keep the evidence for each fact."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from enum import Enum

from .reports import Place, Position, StoredReport, distance_m

_SAMPLE_GAP_S = 300


class Location(Enum):
    ELSEWHERE = "elsewhere"


Value = Location | str | bool


@dataclass(frozen=True)
class Fix:
    report_id: int
    at: float
    position: Position
    accuracy_m: float


@dataclass(frozen=True)
class Fact:
    value: Value
    since: float
    changed: float
    confirmed: float
    doubted: bool = False
    fix: Fix | None = None
    #: The stored report whose reading or word completed the change.
    by: int | None = None


@dataclass(frozen=True)
class Change:
    name: str
    fact: Fact


@dataclass(frozen=True)
class Answer:
    facts: dict[str, Fact | None]
    changes: list[Change]
    newest_fix: Fix | None


def usable_fix(stored: StoredReport, accuracy_max_m: float) -> Fix | None:
    report = stored.report
    if (stored.too_far_ahead or report.accuracy_m is None
            or report.accuracy_m > accuracy_max_m or report.position is None):
        return None
    return Fix(stored.report_id, report.at, report.position, report.accuracy_m)


def newest_fix(reports: Iterable[StoredReport], accuracy_max_m: float) -> Fix | None:
    """The newest usable fix among the reports that count for the place."""
    return max((fix for stored in reports if stored.counts_for("place")
                and (fix := usable_fix(stored, accuracy_max_m))),
               key=lambda fix: (fix.at, fix.report_id), default=None)


def place_reading(fix: Fix, positioned: Iterable[Place]) -> str | Location | None:
    """What one usable fix says: the place it is inside, elsewhere, or nothing."""
    inside = []
    outside = True
    for place in positioned:
        distance = distance_m(fix.position, place.position)
        if distance + fix.accuracy_m <= place.radius_m:
            inside.append((distance, place.name))
        if distance - fix.accuracy_m <= place.radius_m:
            outside = False
    if inside:
        return min(inside)[1]
    return Location.ELSEWHERE if outside else None


@dataclass(frozen=True)
class Sample:
    at: float
    fixes: frozenset[int]


class _FactRun:
    """A word changes the value at once. Readings have to agree across a run."""

    def __init__(self, name: str, changes: list[Change]):
        self.name = name
        self.changes = changes
        self.fact: Fact | None = None
        self._proposed: Value | None = None
        self._since = 0.0
        self._recent: deque[Sample] = deque()
        self._independent = False
        #: The stored report being read.
        self.by: int | None = None

    def _reset(self) -> None:
        self._proposed = None
        self._recent.clear()
        self._independent = False

    def _change(self, reading: Value, at: float, since: float, fix: Fix | None) -> None:
        self.fact = Fact(reading, since, at, at, fix=fix, by=self.by)
        self.changes.append(Change(self.name, self.fact))
        self._reset()

    def _confirm(self, reading: Value, at: float, fix: Fix | None) -> bool:
        if self.fact is not None and self.fact.value == reading:
            self.fact = replace(self.fact, confirmed=at, doubted=False, fix=fix)
            self._reset()
            return True
        return False

    def word(self, reading: Value, at: float, fix: Fix | None = None) -> None:
        if not self._confirm(reading, at, fix):
            self._change(reading, at, at, fix)

    def read(self, reading: Value | None, at: float, *, fix: Fix | None = None,
             sample: Sample | None = None, span_s: float = 0) -> None:
        if reading is None or self._confirm(reading, at, fix):
            return
        if self.fact is not None:
            self.fact = replace(self.fact, doubted=True)

        # A speed run also breaks across a gap too wide to count as consecutive samples.
        if self._proposed != reading or (sample is not None and self._recent
                                        and at - self._recent[-1].at > _SAMPLE_GAP_S):
            self._reset()
            self._proposed, self._since = reading, at
        elif sample is None:
            self._change(reading, at, self._since, fix)
            return

        if sample is not None:
            while self._recent and at - self._recent[0].at > _SAMPLE_GAP_S:
                self._recent.popleft()
            if not self._independent:
                self._independent = any(old.fixes.isdisjoint(sample.fixes) for old in self._recent)
            if self._independent and at - self._since >= span_s:
                self._change(reading, at, self._since, fix)
                return
            self._recent.append(sample)


def _speed_reading(previous: Fix, fix: Fix, threshold_mps: float) -> bool | None:
    elapsed_s = fix.at - previous.at
    if not 0 < elapsed_s <= _SAMPLE_GAP_S:
        return None
    distance = distance_m(previous.position, fix.position)
    error = previous.accuracy_m + fix.accuracy_m
    if (distance - error) / elapsed_s >= threshold_mps:
        return True
    if (distance + error) / elapsed_s < threshold_mps:
        return False
    return None


def _read_place(run: _FactRun, stored: StoredReport, fix: Fix | None,
                positioned: Mapping[str, Place]) -> None:
    report = stored.report
    reading = place_reading(fix, positioned.values()) if fix is not None else None
    if report.event is not None:
        word = Location.ELSEWHERE if report.event == "leave" else report.place
        run.word(word, report.at, fix if word == reading else None)
    elif reading is Location.ELSEWHERE and run.fact is not None and (
            isinstance(run.fact.value, str) and run.fact.value not in positioned):
        return
    else:
        run.read(reading, report.at, fix=fix)


def _read_driving(run: _FactRun, stored: StoredReport, fix: Fix | None, previous: Fix | None,
                  limits: Mapping) -> None:
    report = stored.report
    if report.driving is not None:
        run.word(report.driving, report.at)
        return
    if fix is None:
        return
    threshold_mps = limits["driving_speed_mps"]
    end_s = limits["driving_end_s"]
    if previous is not None:
        reading = _speed_reading(previous, fix, threshold_mps)
        sample = Sample(fix.at, frozenset((previous.report_id, fix.report_id)))
        run.read(reading, fix.at, sample=sample, span_s=end_s if reading is False else 0)
    if report.speed_mps is not None:
        fast = report.speed_mps >= threshold_mps
        sample = Sample(fix.at, frozenset((fix.report_id,)))
        run.read(fast, fix.at, sample=sample, span_s=0 if fast else end_s)


def replay(reports: Iterable[StoredReport], places: Mapping[str, Place], limits: Mapping,
           *, until: float | None = None,
           on_fix: Callable[[Fix, Fact | None, Fact | None], None] | None = None) -> Answer:
    """Work out every change and the latest facts without reading a clock or a store.

    `on_fix` is called for each usable fix, in order, with the place and the driving
    fact as they stand once its report is read.
    """
    changes: list[Change] = []
    place = _FactRun("place", changes)
    driving = _FactRun("driving", changes)
    asleep = _FactRun("asleep", changes)
    positioned = {name: saved for name, saved in places.items() if saved.position is not None}
    previous = newest = None
    for stored in sorted(reports, key=lambda item: (item.report.at, item.report_id)):
        report = stored.report
        if until is not None and report.at > until:
            break
        if stored.too_far_ahead:
            continue
        place.by = driving.by = asleep.by = stored.report_id
        # A report is a reading only for the facts its key gave when it arrived.
        fix = usable_fix(stored, limits["accuracy_max_m"])
        if stored.counts_for("place"):
            _read_place(place, stored, fix, positioned)
            if fix is not None:
                newest = fix
        if stored.counts_for("driving"):
            _read_driving(driving, stored, fix, previous, limits)
            if fix is not None:
                previous = fix
        if report.asleep is not None and stored.counts_for("asleep"):
            asleep.word(report.asleep, report.at)
        if fix is not None and stored.counts_for("place") and on_fix is not None:
            on_fix(fix, place.fact, driving.fact)

    return Answer({"place": place.fact, "driving": driving.fact, "asleep": asleep.fact},
                  changes, newest)


def age_s(fact: Fact, *, now: float) -> float:
    return max(0, now - fact.confirmed)


def stale(fact: Fact, limit_s: float, *, now: float) -> bool:
    return fact.doubted or age_s(fact, now=now) > limit_s
