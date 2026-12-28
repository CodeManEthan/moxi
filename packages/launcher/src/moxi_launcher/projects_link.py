"""The launch settings Projects offers when it adds a project or changes its lead."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

# keep-sorted start
from . import agent_names
from . import catalog
from . import cli
from . import identity
from . import presets
from . import selfrecycle
from . import slots
# keep-sorted end

INTERFACE = 3
ASKS_ON_SET = True

SET_UP = "set_up"
WARN_AT = selfrecycle.WARN_AT
RECYCLE_AT_LIMIT = selfrecycle.RECYCLE_AT_LIMIT
YES, NO = "yes", "no"
OFF = "off"
_MARK_CHOICES = ("20%", "30%", "40%", "50%", "60%", "2x")
_NEXT_START = ("It counts from its next start; a session running now keeps what it "
               "started with. Start it by its name under Agents to use them.")


@dataclass(frozen=True)
class Offer:
    """The seat to edit, the rows to add to place or name it, and the suggested answers.

    A setting with no suggestion is already set or cannot be offered.
    """

    seat: presets.Preset
    added: Mapping[str, object]
    mark: str | None
    restart: str | None


def questions(fields: Mapping[str, object]) -> list[dict]:
    """Preview the settings a lead can answer. No presets file or project is written."""
    lead = fields.get("lead")
    if not isinstance(lead, str) or not lead:
        return []
    if "changed" in fields and "lead" not in (fields["changed"] or ()):
        return []
    if not _can_offer():
        return []
    found = presets.read()
    seat = _seat(found, lead)
    if seat is None:
        return []
    offer = _offer(found, seat, str(fields.get("key") or ""))
    if offer.mark is None and offer.restart is None:
        return []
    later = _later(offer)
    out = [{"key": SET_UP, "text": f"Set up how {lead} starts?",
            "choices": [YES, NO], "suggested": YES, "later": later}]
    if offer.mark is not None:
        marks = [OFF, *(mark for mark in _MARK_CHOICES if selfrecycle.is_mark(mark))]
        if offer.mark not in marks:
            marks.append(offer.mark)
        out.append({
            "key": WARN_AT,
            "text": f"When should {lead} be warned that its context is filling up: at a "
                    "percent of its window, at 2x (a turn costs twice the least it can), "
                    "or never (off)?",
            "choices": marks, "suggested": offer.mark, "after": [SET_UP, YES],
            "later": _later(offer, WARN_AT),
        })
    if offer.restart is not None:
        out.append({
            "key": RECYCLE_AT_LIMIT,
            "text": f"May {lead} write a handoff and restart itself when it is warned? "
                    "It runs in a slot for this.",
            "choices": [YES, NO], "suggested": offer.restart, "after": [SET_UP, YES],
            "later": _later(offer, RECYCLE_AT_LIMIT),
        })
    return out


def _can_offer() -> bool:
    return slots.links("usage") and slots.links("comms")


def _seat(found: presets.Presets, lead: str) -> presets.Preset | None:
    """Find the one seat of the lead, or a new seat if the name is free."""
    candidate = presets.Preset("seat", lead, {"identity": lead})
    if any(problem.level == presets.ERROR for problem in presets.check_preset(candidate)):
        return None
    taking = []
    for seat in found.seats.values():
        name = seat.values.get("identity")
        if isinstance(name, str) and name.casefold() == lead.casefold():
            taking.append(seat)
        elif seat.name.casefold() == lead.casefold():
            return None
    if len(taking) > 1:
        return None
    seat = taking[0] if taking else candidate
    refused = identity.check(lead, agent_names.launch_scope(seat, found.defaults),
                             presets.comms_api(), timeout_s=0.2)
    if isinstance(refused, identity.IdentityRefused) or (
        isinstance(refused, identity.IdentityTaken) and refused.state in ("reserved", "retired")
    ):
        return None
    return seat


def _offer(found: presets.Presets, seat: presets.Preset, project_key: str) -> Offer:
    is_new = seat.name not in found.seats
    request = presets.Request(seat=None if is_new else seat.name)
    laid = presets.layered(request, presets=found)
    mark = None if WARN_AT in seat.values else _suggested_mark(laid)
    added = dict(seat.values) if is_new else {}
    if project_key and not any(catalog.is_set(seat.values.get(row)) for row in presets.PLACE):
        added["project"] = project_key
    restart = None
    if RECYCLE_AT_LIMIT not in seat.values and _can_restart(laid, seat, added):
        restart = YES if laid.defaults.get(RECYCLE_AT_LIMIT) == selfrecycle.RELAUNCH else NO
    return Offer(seat, added, mark, restart)


def _suggested_mark(laid: presets.Layered) -> str:
    mark = laid.values.get(WARN_AT)
    source = laid.sources.get(WARN_AT)
    if source == presets.LEFT_OUT or presets._no_default_mark(
        laid.harness, laid.preset, scratch=bool(laid.place.get("scratch")), source=source,
    ):
        return OFF
    return str(mark) if selfrecycle.is_mark(mark) else OFF


def _can_restart(laid: presets.Layered, seat: presets.Preset,
                 added: Mapping[str, object]) -> bool:
    if not slots.links("turns") or seat.values.get("target", "slot") != "slot":
        return False
    values = {
        **laid.values,
        "scratch": bool(laid.place.get("scratch")) and "project" not in added,
        RECYCLE_AT_LIMIT: selfrecycle.RELAUNCH,
    }
    return selfrecycle.missing(harness=laid.harness, target="slot", in_slot=True, cwd=None,
                               values=values, source=presets.PRESET, unplaced=True) is None


def _restart_values(value: str) -> dict[str, str]:
    if value == YES:
        return {RECYCLE_AT_LIMIT: selfrecycle.RELAUNCH, "target": "slot"}
    return {RECYCLE_AT_LIMIT: OFF}


def _later(offer: Offer, key: str = SET_UP) -> str:
    values = dict(offer.added)
    if offer.mark is not None and key in (SET_UP, WARN_AT):
        values[WARN_AT] = offer.mark
    if offer.restart is not None and key in (SET_UP, RECYCLE_AT_LIMIT):
        values.update(_restart_values(offer.restart))
    if "target" in offer.seat.values:
        values.pop("target", None)
    return cli.command_line(["moxi", "launcher", "presets", "set", "seat", offer.seat.name,
                             *(f"{name}={value}" for name, value in values.items())])


def answer(project, key: str, value: str) -> str | None:
    """Save the answered setting to the lead's seat and describe what it does."""
    if key == SET_UP:
        return None
    if key not in (WARN_AT, RECYCLE_AT_LIMIT):
        raise ValueError(f"unknown launch setting {key!r}")
    if key == RECYCLE_AT_LIMIT and value not in (YES, NO):
        raise ValueError("self-restart takes yes or no")
    lead = project.lead
    said = ""

    def prepare(found: presets.Presets) -> tuple[str, Mapping[str, object]]:
        nonlocal said
        seat = _seat(found, lead) if lead and _can_offer() else None
        if seat is None:
            raise _Kept(f"{lead}'s seat is no longer available for this answer.")
        if key in seat.values:
            raise _Kept(f"{key} is already set in seat {seat.name}. Its value was kept.")
        offer = _offer(found, seat, project.key)
        values = dict(offer.added)
        if key == WARN_AT:
            values[key] = value
            said = (f"{lead}'s context warning is off (seat {seat.name})." if value == OFF
                    else f"{lead} is warned at {value} (seat {seat.name}).")
        elif offer.restart is None:
            raise _Kept(f"Self-restart is no longer offered for seat {seat.name}.")
        else:
            values.update(_restart_values(value))
            if "target" in seat.values:
                values.pop("target", None)
            said = (f"{lead}'s self-restart is off." if value == NO
                    else _restart_note(project, found, seat, values))
        return seat.name, values

    try:
        presets.save("seat", prepare)
    except _Kept as exc:
        return str(exc)
    return f"{said} {_NEXT_START}"


class _Kept(Exception):
    """An answer that leaves the presets file as it is."""


def _restart_note(project, found: presets.Presets, seat: presets.Preset,
                  values: Mapping[str, object]) -> str:
    seat = replace(seat, values={**seat.values, **values})
    candidate = replace(found, seats={**found.seats, seat.name: seat})
    laid = presets.layered(presets.Request(seat=seat.name), presets=candidate)
    if laid.place.get("project") == project.key:
        cwd = project.root
    else:
        cwd, _, _ = presets._place(laid.place, project.root, slots.links, seat.where)
    missing = selfrecycle.missing(harness=laid.harness, target="slot", in_slot=True,
                                  cwd=cwd, values=laid.values, source=presets.PRESET)
    lead = project.lead
    if missing is not None:
        return (f"{lead}'s self-restart is set, but its launch {missing.problem}. "
                f"To use it, {missing.hint}.")
    if _suggested_mark(laid) == OFF:
        return (f"{lead} may restart itself, but nothing tells it when, "
                "since its warning is off.")
    return f"{lead} restarts itself, in a slot."
