"""The rounds one agent's name is on, within a span of time: what the page's name read
answers.

**The name** is matched exactly, as rounds stores it: a lead's name and a build's
current `builder` record are read as given, and the page's picker offers comms' bound
names in their qualified form (`name@scope`, bare for a global name). A name stored in
another form doesn't match.

**The span** runs from `since` to `until`, both included; `until` None runs to now.
Times are compared as instants, so `2026-11-04T10:44:00Z` and
`2026-11-04T10:44:00+00:00` are one time; an event whose time can't be read is in no
span.

**A round** is on the name when the name is its lead now (its own, else its
project's), or when the name is the builder of one of its builds that was
commissioned by the span's end and is open, or acted on at or after the span's start.
The rounds read are the open ones and those that ended at or after the span's start.

**Its events** are those in the span: every event of a round the name leads, and of a
round it builds in alone, the events that belong to one of its stages. The newest
`EVENTS_MAX` are carried, oldest first, and `older` counts those left out.

**Its questions** are the operator's open questions asked in the span: those the name
asked, where rounds records the asker (a question's `by`), and those of the rounds the
name leads. Nothing is read here: the caller hands in each round's facts (`facts`,
made from its part while its row is made and kept beside it) and what waits on the
operator, as the board's gather made them.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple

from . import board, checking, step_workers

#: The most events one answer carries; older ones in the span are counted in `older`.
EVENTS_MAX = 500


def when(text: Any) -> dt.datetime | None:
    """`text` as an instant, None when it isn't an ISO 8601 time. A time with no zone
    is read as UTC, as rounds writes every time in UTC."""
    if not isinstance(text, str) or not text:
        return None
    try:
        found = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    return found if found.tzinfo is not None else found.replace(tzinfo=dt.UTC)


class Span:
    """From `since` to `until`, both included; `until` None runs to now."""

    def __init__(self, since: dt.datetime, until: dt.datetime | None):
        self.since = since
        self.until = until

    def holds(self, at: Any) -> bool:
        found = when(at)
        return found is not None and found >= self.since and (
            self.until is None or found <= self.until)

    def started_by_end(self, at: Any) -> bool:
        found = when(at)
        return found is not None and (self.until is None or found <= self.until)

    def after_start(self, at: Any) -> bool:
        found = when(at)
        return found is not None and found >= self.since


class Built(NamedTuple):
    """One build's act as the name read needs it: its stage, its builder now, when it
    was commissioned, whether it ended and when its act was."""

    stage: Any
    builder: str | None
    commissioned_at: Any
    ended: bool
    act_at: Any


class Said(NamedTuple):
    """One event as the name read needs it: its number, its time, its step and the
    stage its step gives (`stage`), the stage it names (`named`), and its words."""

    n: Any
    at: Any
    step: str | None
    stage: Any
    named: Any
    words: str


@dataclass(frozen=True)
class Facts:
    """What the name read needs of one round, with no log or fold of it: its name and
    project, its lead's name (its own, else its project's), its step
    (`board.step_of`), how and when it ended, each build's act (`Built`) and each event
    (`Said`)."""

    name: str
    project: str
    lead: str | None
    step: Mapping | None
    ended: Mapping | None
    built: tuple[Built, ...]
    said: tuple[Said, ...]


def facts(part_: board.Part) -> Facts:
    """The round's facts for the name read, from its part."""
    state = part_.state
    built = []
    for act in board.acts(part_):
        build = act["build"]
        built.append(Built(build.stage, step_workers.build_worker(state, build).builder,
                           checking.commission_of(state, build).get("at"),
                           build.ended is not None, act["event"].get("at")))
    said = []
    for event in state.history:
        step, stage = board.event_step(event)
        said.append(Said(event.get("n"), event.get("at"), step, stage, event.get("stage"),
                         board.act_words(event)))
    lead = part_.lead
    ended = state.ended
    return Facts(part_.name, part_.found.project,
                 None if lead is None else lead.get("name"), board.step_of(part_),
                 None if ended is None else {"how": ended.how, "at": ended.at},
                 tuple(built), tuple(said))


def _stages_built(facts_: Facts, name: str, span: Span) -> list[str]:
    """The stages of the round whose build `name` holds within the span, in the order
    commissioned, each once."""
    made: list[str] = []
    for one in facts_.built:
        if one.builder != name or not span.started_by_end(one.commissioned_at):
            continue
        if not one.ended or span.after_start(one.act_at):
            if one.stage not in made:
                made.append(one.stage)
    return made


def _event(name: str, said: Said) -> dict:
    return {"round": name, "stage": said.stage if said.stage is not None else said.named,
            "step": said.step, "n": said.n, "at": said.at, "words": said.words}


def _of_stages(said: Said, stages: Iterable[str]) -> bool:
    return said.stage in stages or said.named in stages


def named(name: str, span: Span, rounds_: Iterable[Facts], waiting: Mapping) -> dict:
    """What the name read answers for `name` within `span`, from the rounds' facts
    `rounds_` and `waiting`, the board's value of what waits on the operator: the rounds
    the name is on with their step, their events in the span and the open questions
    asked in it."""
    rounds: list[dict] = []
    found_events: list[dict] = []
    led: set[str] = set()
    for one in rounds_:
        leads_it = one.lead is not None and one.lead == name
        stages = _stages_built(one, name, span)
        if not leads_it and not stages:
            continue
        if leads_it:
            led.add(one.name)
        rounds.append({
            "round": one.name, "project": one.project, "leads": leads_it,
            "stages": stages, "step": None if one.step is None else dict(one.step),
            "ended": None if one.ended is None else dict(one.ended)})
        for said in one.said:
            if span.holds(said.at) and (leads_it or _of_stages(said, stages)):
                found_events.append(_event(one.name, said))
    found_events.sort(key=lambda one: (when(one["at"]), one["round"], one["n"] or 0))
    older = max(0, len(found_events) - EVENTS_MAX)
    asked = [dict(one) for one in waiting.get("questions", ())
             if span.holds(one.get("at"))
             and (one.get("by") == name or one.get("holder") in led)]
    asked.sort(key=lambda one: (when(one["at"]), one.get("holder") or "", one.get("id") or ""))
    rounds.sort(key=lambda one: one["round"])
    return {"rounds": rounds, "events": found_events[older:], "older": older,
            "questions": asked}


__all__ = [
    "Built",
    "EVENTS_MAX",
    "Facts",
    "Said",
    "Span",
    "facts",
    "named",
    "when",
]
