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
name leads. Nothing is read here: the caller hands in the parts and what waits on the
operator, as the board's gather made them.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from typing import Any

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


def _stages_built(part_: board.Part, name: str, span: Span) -> list[str]:
    """The stages of the round whose build `name` holds within the span, in the order
    commissioned, each once."""
    made: list[str] = []
    for act in board.acts(part_):
        build = act["build"]
        commission = checking.commission_of(part_.state, build)
        builder = step_workers.build_worker(part_.state, build).builder
        if builder != name or not span.started_by_end(commission.get("at")):
            continue
        if build.ended is None or span.after_start(act["event"].get("at")):
            if build.stage not in made:
                made.append(build.stage)
    return made


def _event(name: str, event: Mapping) -> dict:
    step, stage = board.event_step(event)
    return {"round": name, "stage": stage if stage is not None else event.get("stage"),
            "step": step, "n": event.get("n"), "at": event.get("at"),
            "words": board.act_words(event)}


def _of_stages(event: Mapping, stages: Iterable[str]) -> bool:
    _step, stage = board.event_step(event)
    return stage in stages or event.get("stage") in stages


def named(name: str, span: Span, parts: Iterable[board.Part],
          waiting: Mapping) -> dict:
    """What the name read answers for `name` within `span`, from the rounds `parts` and
    `waiting`, the board's value of what waits on the operator: the rounds the name is
    on with their step, their events in the span and the open questions asked in it."""
    rounds: list[dict] = []
    found_events: list[dict] = []
    led: set[str] = set()
    for part_ in parts:
        state = part_.state
        lead = part_.lead
        leads_it = lead is not None and lead.get("name") == name
        stages = _stages_built(part_, name, span)
        if not leads_it and not stages:
            continue
        if leads_it:
            led.add(part_.name)
        ended = state.ended
        rounds.append({
            "round": part_.name, "project": part_.found.project, "leads": leads_it,
            "stages": stages,
            "step": board.step_of(part_),
            "ended": None if ended is None else {"how": ended.how, "at": ended.at}})
        for event in state.history:
            if span.holds(event.get("at")) and (leads_it or _of_stages(event, stages)):
                found_events.append(_event(part_.name, event))
    found_events.sort(key=lambda one: (when(one["at"]), one["round"], one["n"] or 0))
    older = max(0, len(found_events) - EVENTS_MAX)
    asked = [dict(one) for one in waiting.get("questions", ())
             if span.holds(one.get("at"))
             and (one.get("by") == name or one.get("holder") in led)]
    asked.sort(key=lambda one: (when(one["at"]), one.get("holder") or "", one.get("id") or ""))
    rounds.sort(key=lambda one: one["round"])
    return {"rounds": rounds, "events": found_events[older:], "older": older,
            "questions": asked}


__all__ = ["EVENTS_MAX", "Span", "when", "named"]
