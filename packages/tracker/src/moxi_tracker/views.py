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
    address = data.get("address")
    if address is not None and address["text"] is not None:
        value += ": " + address_words(address)
    elif data.get("kind") == "elsewhere" and "nearest_place" in data:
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


def address_words(address: dict) -> str:
    text, name = address["text"], address["name"]
    if address["word"] == "at":
        return f"at {name}, {text}"
    if address["word"] == "near":
        distance = f" ({address['distance_m']} m)" if "distance_m" in address else ""
        return f"{text}, near {name}{distance}"
    if address["word"] == "several":
        return f"{text}, one of several places there"
    return text


def address_line(data: dict) -> str | None:
    """The line under a place that says where its address came from, or why it has none."""
    address = data.get("address")
    if address is not None:
        source = f"looked up {times.duration(address['age_s'])} ago; {address['credit']}"
        if address["text"] is None:
            return f"no address: the map has none here ({source})"
        return f"address {source}"
    if "no_address" in data:
        return f"no address: {data['no_address']}"
    return None


def stop_lines(data: dict) -> list[str]:
    """The lines under a stay elsewhere in history, for each stop in it."""
    lines = []
    for stop in data.get("stops", ()):
        span = f"stop {times.moment(stop['since'])} to {times.moment(stop['until'])}"
        address = stop.get("address")
        if address is not None and address["text"] is not None:
            lines.append(f"{span}: {address_words(address)}")
        else:
            lines.append(span)
        lines.append(f"  {address_line(stop)}")
    return lines


def lookup_view(answer, *, coordinates: bool) -> dict:
    found = answer.found
    data = {"id": answer.answer_id, "looked_up": answer.looked_up, "provider": answer.provider,
            "address": found.address, "name": found.name, "relation": found.relation,
            "kind": found.kind, "distance_m": found.distance_m, "accuracy_m": answer.accuracy_m,
            "credit": found.credit}
    if coordinates:
        data.update(answer.position._asdict())
    return data


def lookup_line(data: dict) -> str:
    words = data["address"] or "no address"
    if data["name"] is not None:
        words = f"{data['name']}, {words}"
    elif data["relation"] is not None:
        words += ", one of several places there"
    position = f" ({data['lat']:g}, {data['lon']:g})" if "lat" in data else ""
    return (f"{data['id']}  {times.moment(data['looked_up'])}  {words}{position}  "
            f"{data['credit']}")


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


def ask_view(ask, *, told: dict | None = None) -> dict:
    data = {"id": ask.ask_id, "kind": ask.kind, "place": ask.place, "agent": ask.agent,
            "made": ask.made, "until": ask.until}
    if ask.ended is not None:
        data.update(ended_by=ask.ended_by, change_at=ask.change_at,
                    change_arrived=ask.change_arrived, told=told)
    return data


def ask_line(data: dict) -> str:
    what = {"leaves": f"leaves {data['place']}", "arrives": f"arrives at {data['place']}",
            "driving": "starts driving", "awake": "wakes up"}[data["kind"]]
    head = f"{data['id']}  {data['agent']}: when the person {what}"
    if "ended_by" not in data:
        return f"{head}, until {times.moment(data['until'])}"
    if data["ended_by"] == "change":
        end = f"ended by the change at {times.moment(data['change_at'])}"
    else:
        end = f"ran out at {times.moment(data['until'])}"
    told = data["told"]
    telling = "not told yet" if told is None else told["words"]
    return f"{head}; {end}; {telling}"


def show(data, lines, *, as_json: bool) -> int:
    if as_json:
        print(json.dumps(data))
    else:
        print(*lines, sep="\n")
    return 0
