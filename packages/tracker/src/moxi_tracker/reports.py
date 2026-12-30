"""Normalize command reports and measure distances between fixes and places."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from typing import NamedTuple

FUTURE_S = 300
EVENTS = ("at", "enter", "leave")
FACTS = ("place", "driving", "asleep")


class Position(NamedTuple):
    lat: float
    lon: float


@dataclass(frozen=True)
class Report:
    at: float
    lat: float | None = None
    lon: float | None = None
    accuracy_m: float | None = None
    speed_mps: float | None = None
    driving: bool | None = None
    asleep: bool | None = None
    event: str | None = None
    place: str | None = None

    @property
    def position(self) -> Position | None:
        if self.lat is not None and self.lon is not None:
            return Position(self.lat, self.lon)
        return None


FIELDS = tuple(field.name for field in fields(Report))


@dataclass(frozen=True)
class StoredReport:
    report_id: int
    sender: str
    arrived: float
    report: Report
    #: The facts a door report counts for, kept from its arrival. None counts for all.
    counts: frozenset[str] | None = None

    def counts_for(self, fact: str) -> bool:
        return self.counts is None or fact in self.counts

    @property
    def too_far_ahead(self) -> bool:
        return self.report.at > self.arrived + FUTURE_S


@dataclass(frozen=True)
class Place:
    name: str
    position: Position | None = None
    radius_m: float | None = None


def number(value, name: str, *, minimum: float | None = None,
           maximum: float | None = None) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            result = float(value)
        except OverflowError:
            result = math.inf
        if (math.isfinite(result) and (minimum is None or result >= minimum)
                and (maximum is None or result <= maximum)):
            return result
    raise ValueError(f"{name} must be a finite number"
                     + (f" from {minimum:g} to {maximum:g}" if maximum is not None else
                        f" at least {minimum:g}" if minimum is not None else ""))


def place_name(value: object) -> str:
    if isinstance(value, str) and value.strip() and value.isprintable():
        return value.strip()
    raise ValueError("give a nonempty place name on one line")


def position(lat, lon) -> Position:
    return Position(number(lat, "lat", minimum=-90, maximum=90),
                    number(lon, "lon", minimum=-180, maximum=180))


def parse_report(raw: object) -> Report | None:
    """Return a report, or None for a non-report OwnTracks message."""
    if not isinstance(raw, dict):
        raise ValueError("each report must be a JSON object")
    values = _owntracks(raw) if "_type" in raw else raw
    if values is None:
        return None
    at = number(values.get("at"), "at")
    lat = lon = accuracy_m = speed_mps = None
    if any(values.get(key) is not None for key in ("lat", "lon", "accuracy_m", "speed_mps")):
        lat, lon = position(values.get("lat"), values.get("lon"))
        accuracy_m = number(values.get("accuracy_m"), "accuracy_m", minimum=0)
        if values.get("speed_mps") is not None:
            speed_mps = number(values["speed_mps"], "speed_mps", minimum=0)
    event = values.get("event")
    name = values.get("place")
    if event is not None or name is not None:
        name = place_name(name)
        if event is None:
            event = "at"
        if event not in EVENTS:
            raise ValueError("event must be at, enter or leave")
    asleep, driving = values.get("asleep"), values.get("driving")
    for key, value in (("asleep", asleep), ("driving", driving)):
        if value is not None and not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
    return Report(at=at, lat=lat, lon=lon, accuracy_m=accuracy_m, speed_mps=speed_mps,
                  driving=driving, asleep=asleep, event=event, place=name)


def _owntracks(raw: dict) -> dict | None:
    match raw["_type"]:
        case "location":
            speed = raw.get("vel")
            return {"at": raw.get("tst"), "lat": raw.get("lat"), "lon": raw.get("lon"),
                    "accuracy_m": number(raw.get("acc"), "acc", minimum=0),
                    "speed_mps": None if speed is None or speed_unknown(speed)
                    else number(speed, "vel", minimum=0) / 3.6}
        case "transition":
            event = raw.get("event")
            if event not in ("enter", "leave"):
                raise ValueError("an OwnTracks transition must be enter or leave")
            return {"at": raw.get("tst"), "event": event, "place": raw.get("desc")}
        case _:
            return None


def speed_unknown(speed: object) -> bool:
    """Whether an OwnTracks `vel` is the negative number a phone sends for no speed."""
    return isinstance(speed, (int, float)) and not isinstance(speed, bool) and speed < 0


def distance_m(first: Position, second: Position) -> float:
    lat1, lon1 = map(math.radians, first)
    lat2, lon2 = map(math.radians, second)
    arc = (math.sin((lat2 - lat1) / 2) ** 2
           + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6_371_008.8 * math.asin(math.sqrt(min(1, arc)))
