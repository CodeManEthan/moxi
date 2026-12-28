"""The launch settings Projects offers when it adds a project or changes its lead."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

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
    offer = _offer(presets.read(), lead, str(fields.get("key") or ""))
    if offer is None or (offer.mark is None and offer.restart is None):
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


def _offer(found: presets.Presets, lead: str, project_key: str) -> Offer | None:
    seat = _seat(found, lead)
    if seat is None:
        return None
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
    """Handle an answer sent by Projects."""
    if key == SET_UP:
        return None
    raise NotImplementedError("saving the lead's launch settings")
