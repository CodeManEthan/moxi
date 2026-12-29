"""Render the facts and stored rows for a Tracker command."""

from __future__ import annotations

import json
from dataclasses import asdict

from moxi import times

from . import answers
from .keys import Key
from .reports import FACTS, Place, StoredReport, distance_m


def fact_view(name: str, fact: answers.Fact | None, places: dict[str, Place], *,
              now: float, limit_s: float, coordinates: bool) -> dict:
    if fact is None:
        return {"value": None, "since": None, "confirmed": None, "age_s": None,
                "stale": False, "doubted": False}
    value = fact.value
    data = {"value": value, "since": fact.since, "confirmed": fact.confirmed,
            "age_s": answers.age_s(fact, now=now),
            "stale": answers.stale(fact, limit_s, now=now), "doubted": fact.doubted}
    if name != "place":
        return data

    if value is answers.Location.ELSEWHERE:
        data["value"] = value.value
        data["kind"] = "elsewhere"
        if fact.fix is not None:
            nearest = min(
                ((distance_m(fact.fix.position, place.position), place.name)
                 for place in places.values() if place.position is not None), default=None,
            )
            if nearest is not None:
                distance, nearby = nearest
                data.update(nearest_place=nearby, distance_m=round(distance))
    else:
        data.update(kind="named", registered=value in places)
    if coordinates and fact.fix is not None:
        data.update(fact.fix.position._asdict(), accuracy_m=fact.fix.accuracy_m)
    return data


def fact_line(name: str, data: dict) -> str:
    value = data["value"]
    if value is None:
        return "unknown"
    if isinstance(value, bool):
        value = "yes" if value else "no"
    if data.get("kind") == "elsewhere" and "nearest_place" in data:
        value += f", {data['distance_m']} m from {data['nearest_place']}"
    if data.get("registered") is False:
        value += " (not in your places)"
    if "lat" in data:
        value += f" ({data['lat']:g}, {data['lon']:g}, ±{data['accuracy_m']:g} m)"
    age = times.duration(data["age_s"])
    confirmation = "said" if name == "asleep" else "confirmed"
    if data["stale"]:
        doubt = " (a later report disagrees)" if data["doubted"] else ""
        return f"last known: {value}, {confirmation} at {times.moment(data['confirmed'])} ({age} ago){doubt}"
    return f"{value}, since {times.moment(data['since'])} ({confirmation} {age} ago)"


def report_view(stored: StoredReport, *, coordinates: bool) -> dict:
    fields = {name: value for name, value in asdict(stored.report).items()
              if value is not None and (coordinates or name not in ("lat", "lon"))}
    counts = {} if stored.counts is None else {
        "counts_for": [fact for fact in FACTS if fact in stored.counts]}
    return {"id": stored.report_id, "sender": stored.sender, "arrived": stored.arrived,
            "too_far_ahead": stored.too_far_ahead, **counts, **fields}


def report_line(data: dict) -> str:
    report_at = times.moment(data["at"], show_seconds=True)
    arrived = times.moment(data["arrived"], show_seconds=True)
    fields = []
    if "event" in data:
        fields.append(f"{data['event']} {data['place']}")
    for name in ("driving", "asleep"):
        if name in data:
            fields.append(f"{name} {'yes' if data[name] else 'no'}")
    if "accuracy_m" in data:
        position = f" {data['lat']:g}, {data['lon']:g}" if "lat" in data else ""
        fields.append(f"fix{position} (±{data['accuracy_m']:g} m)")
    if "speed_mps" in data:
        fields.append(f"{data['speed_mps']:g} m/s")
    if data["too_far_ahead"]:
        fields.append("too far ahead on arrival")
    detail = ", ".join(fields) or "no readings"
    if "counts_for" in data:
        detail += f"; counts for {', '.join(data['counts_for']) or 'nothing'}"
    return f"{data['id']}  {report_at}  {data['sender']} (received {arrived})  {detail}"


def place_view(place: Place, *, coordinates: bool) -> dict:
    data = {"name": place.name, "radius_m": place.radius_m}
    if coordinates and place.position is not None:
        data.update(place.position._asdict())
    return data


def place_line(data: dict) -> str:
    name, radius_m = data["name"], data["radius_m"]
    if radius_m is None:
        return f"{name} (events only)"
    position = f", {data['lat']:g}, {data['lon']:g}" if "lat" in data else ""
    return f"{name} ({radius_m:g} m radius{position})"


def key_view(key: Key) -> dict:
    return {"name": key.name, "gives": list(key.gives), "made": key.made,
            "last_report": key.last_report}


def key_line(data: dict) -> str:
    gives = ", ".join(data["gives"]) or "nothing"
    last = ("no report yet" if data["last_report"] is None
            else f"last report {times.moment(data['last_report'])}")
    return f"{data['name']}  gives {gives}  added {times.moment(data['made'])}  {last}"


def show(data, lines, *, as_json: bool) -> int:
    if as_json:
        print(json.dumps(data))
    else:
        print(*lines, sep="\n")
    return 0
