"""The act's settler: which agent of a session ran a claim or a commission.

`acts.start_settler` starts one detached process per act, `python -m
moxi_rounds.settler GIVEN`, GIVEN being the act as JSON (round, stage, build, step, act
id, verb, harness, session, `sole` and the deadline, 60 s after the act; `stage` and
`build` are None for a round's own step claim). No file is left:
the process holds the act in its own arguments, and exits at the sighting or the
deadline.

**The read** (`look`). Once a second until the deadline it reads through sessions the
records written since its last read (`records_since`) of the session's own record and
of each of its subagents (`subagents`: Claude Code's `agent-<id>.jsonl`, a Codex spawned
thread's own rollout, an OpenCode child session; for Codex and OpenCode the children of
children too). In each it looks for a tool result whose last line with text is the act's
line and whose call, in the same record, names the verb (`rounds claim` or `rounds
commission`) in its input.

**The sighting.** The first read that finds it settles the agent:

- in one subagent's record: that subagent, its id the record's own;
- in the session's own record only: the main loop, when the act was `sole` and at every
  read until then the subagents were listed (or there were none) and no record's read
  failed. Otherwise not known. A call the session's own record says a subagent made
  (an old Claude Code transcript holds its subagents' lines) is never the main loop's;
- in two records at once: not known.

On a sighting it appends `act.agent = {act, agent}` (agent None for the main loop) under
the round's lock and exits. With no sighting by the deadline, with sessions not
installed, or with no record of the session found, it writes nothing: the agent is not
known.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from . import acts
from .errors import UnfencedTest

#: How often the settler reads, in seconds.
EVERY_S = 1.0
#: How deep the settler follows a Codex or OpenCode subagent's own subagents.
DEPTH = 8
#: The record kinds the settler reads.
KINDS = ("tool_call", "tool_result")
#: A listing's states that say every subagent was listed.
_WHOLE = ("listed", "none")
#: The harness whose listing of a session already holds every agent of it.
_LISTS_ALL = "claude"


@dataclass(frozen=True)
class Settled:
    """A sighting that settles the act's agent: `agent` is the subagent's id, None for
    the session's main loop."""

    agent: str | None


@dataclass
class _Record:
    """One record the settler reads: its `agent` (None for the session's own), its
    source, the cursor sessions handed back, and each call seen in it by id, with
    whether its input names the verb (`True`, or `SIDECHAIN` for a call the session's
    own record says a subagent made)."""

    agent: str | None
    source: object
    cursor: str | None = None
    calls: dict = field(default_factory=dict)


SIDECHAIN = "sidechain"


def names_verb(tool_input, verb: str) -> bool:
    """Whether a call's input names `rounds <verb>`, as written or inside JSON."""
    text = tool_input if isinstance(tool_input, str) else json.dumps(tool_input,
                                                                      default=str)
    return re.search(rf"\brounds\W+{re.escape(verb)}\b", text) is not None


def _listed(api, source, depth: int = 0) -> tuple[list, bool]:
    """Every subagent of `source`, and whether the listing was whole."""
    try:
        listing = api.subagents(source)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - a listing that fails is not whole
        return [], False
    whole = listing.state in _WHOLE and not listing.unreadable_parts
    found = list(listing.entries)
    if getattr(source, "harness", None) != _LISTS_ALL and depth < DEPTH:
        for entry in listing.entries:
            more, more_whole = _listed(api, entry.source, depth + 1)
            found += more
            whole = whole and more_whole
    return found, whole


def _sighted(api, record: _Record, *, act: str, verb: str) -> bool | None:
    """Read what `record` gained since its last read: True when it holds the act's call
    result, `SIDECHAIN` when it does from a call a subagent made, False when it
    does not, None when the read failed."""
    try:
        batch = api.records_since(record.source, record.cursor, kinds=KINDS)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - a read that fails leaves the main loop unknown
        return None
    if batch.reset:
        record.calls.clear()
    record.cursor = batch.cursor
    seen: bool | str = False
    for one in batch.records:
        if one.kind == "tool_call":
            if names_verb(one.input, verb):
                inline = record.agent is None and one.agent_id is not None
                record.calls[one.call_id] = SIDECHAIN if inline else True
        elif one.kind == "tool_result" and record.calls.get(one.call_id):
            if isinstance(one.output, str) and acts.ends_with_act(one.output, act):
                seen = seen or record.calls[one.call_id]
    return seen


def look(api, own, *, act: str, verb: str, sole: bool, deadline_s: float,
         clock: Callable[[], float] = time.time,
         sleep: Callable[[float], None] = time.sleep) -> Settled | None:
    """Read the session whose own record is the source `own` through sessions' API
    `api` until the act's call result is seen or `deadline_s` (on `clock`) passes, and
    say whose record held it: `Settled`, or None when the agent is not known."""
    records: dict[str | None, _Record] = {None: _Record(None, own)}
    whole = True
    while True:
        entries, listed_whole = _listed(api, own)
        whole = whole and listed_whole
        for entry in entries:
            if entry.agent_id not in records:
                records[entry.agent_id] = _Record(entry.agent_id, entry.source)
        sightings: dict[str | None, bool | str] = {}
        for key, record in records.items():
            seen = _sighted(api, record, act=act, verb=verb)
            if seen is None:
                whole = False
            elif seen:
                sightings[key] = seen
        if len(sightings) > 1:
            return None
        if sightings:
            [(key, seen)] = sightings.items()
            if key is not None:
                return Settled(key)
            if sole and whole and seen is True:
                return Settled(None)
            return None
        if clock() >= deadline_s:
            return None
        sleep(EVERY_S)


def own_source(api, harness: str, session: str, *, deadline_s: float,
               clock: Callable[[], float] = time.time,
               sleep: Callable[[float], None] = time.sleep):
    """The session's own record as sessions finds it, asked once a second until
    `deadline_s`; None when no root holds it by then."""
    while True:
        try:
            found = api.find(harness, session)
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 - the config can't be read: nothing to read
            return None
        if found.hits:
            return found.hits[0].source
        if clock() >= deadline_s:
            return None
        sleep(EVERY_S)


def record_agent(name: str, act: str, agent: str | None, *, by: str | None = None,
                 at: str | None = None) -> bool:
    """Append `act.agent` for `act` to the round `name`, under its lock; False when the
    round's log already settles that act."""
    from . import actors, folders, write

    project, slug = folders.split(name)
    home = folders.home(project)
    if by is None:
        try:
            by = actors.default()
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 - the user has no name: the module's then
            by = "rounds"

    def event(view, _result):
        if any(one.get("type") == "act.agent" and one.get("act") == act
               for one in view.state.history):
            return None
        return write.Entry("act.agent", {"act": act, "agent": agent})

    written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                           event=event, at=at)
    return bool(written.events)


def settle(given: dict, *, api=None, clock: Callable[[], float] = time.time,
           sleep: Callable[[float], None] = time.sleep) -> Settled | None:
    """Settle the act `given` describes and record its agent; the sighting, or None
    when the agent is not known and nothing was written. `api` stands in for sessions'
    API."""
    api = acts.sessions_api() if api is None else api
    if api is None or not given.get("harness") or not given.get("session"):
        return None
    deadline_s = float(given["deadline_s"])
    own = own_source(api, given["harness"], given["session"], deadline_s=deadline_s,
                     clock=clock, sleep=sleep)
    if own is None:
        return None
    found = look(api, own, act=given["act"], verb=given["verb"],
                 sole=given.get("sole") is True, deadline_s=deadline_s, clock=clock,
                 sleep=sleep)
    if found is not None:
        record_agent(given["name"], given["act"], found.agent)
    return found


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        given = json.loads(argv[0])
    except (IndexError, ValueError):
        return 2
    try:
        settle(given)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - a settler that fails leaves the agent not known
        return 1
    return 0



__all__ = ["EVERY_S", "DEPTH", "KINDS", "SIDECHAIN", "Settled", "names_verb", "look",
           "own_source", "record_agent", "settle", "main"]


if __name__ == "__main__":
    sys.exit(main())
