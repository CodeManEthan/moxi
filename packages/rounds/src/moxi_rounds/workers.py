"""Who works on a build, from the claims its round's log holds, and when each one's
record ended.

A worker is a claim (`build.claimed`): its role, the harness and session the claim
found, its launcher request id (`launch`) when stamped, and its agent once the act's
settler wrote `act.agent` for it (`known`). The first `act.agent` of an act counts.
Until one is written, and for good where none is, the agent is not known and the claim
stands for its session only. `step_claims` reads the active `step.claimed` record of
each round's own step (later claim replacing the earlier active one while every claim
stays in the log), settled the same way.

**When a record ends** (`read`), the first of these, read from the logs in time order
each time:

1. `superseded`: a later claim of the same role on the build.
2. `yielded`: a claim by the agent that commissioned the build, made while another
   agent's record of that role is open, ends at once and replaces nothing. The
   commissioning agent is the commission's `started_in`: a claim is its when the claim
   names the same harness and session and either the same known agent or, while
   `started_in`'s agent is not known, the main loop.
3. `moved`: a later claim by the same known agent on another build, of any round
   among the logs read. A yielded claim replaces nothing, so it moves nothing either.
4. `build`: the build ended (`finish.done`, `build.dropped` or `round.dropped`).

Two claims are by the same agent only when both agents are known and name the same
harness, session and agent (None for the main loop): a claim whose agent is not known
is never the same agent as another.

**Started in** (`started_in`): the session a build's commission ran in, with its agent
settled the same way, `{harness, session, agent, known, at}`; None where the commission
found no session. No value here holds an act's id.

Nothing here reads a file or writes: the caller passes each round's history.
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from . import builds
from . import state as states

SUPERSEDED, YIELDED, MOVED, BUILD = "superseded", "yielded", "moved", "build"
#: Why a worker's record ended.
WHYS = (SUPERSEDED, YIELDED, MOVED, BUILD)

#: The events that end a build of their `stage`.
_ENDS_STAGE = ("finish.done", "build.dropped")

#: The types of event `read` reads of a history: a history cut to them gives the same
#: workers.
READS = frozenset({"act.agent", "build.claimed", "build.commissioned", "round.dropped",
                   *_ENDS_STAGE})


@dataclass(frozen=True)
class Claim:
    """One claim of a build: the round that holds it, its line `n` and time `at`, the
    `stage`, the build's id (`build`), the `role`, the `harness` and `session` the act
    found, and its `agent` when `known`."""

    name: str
    n: int
    at: str | None
    stage: str
    build: str
    role: str
    harness: str | None
    session: str | None
    agent: str | None
    known: bool
    launch: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.name, self.build)

    def is_same_agent(self, other: Claim) -> bool:
        """Whether `other` was made by this claim's agent: both known, of one session."""
        return (self.known and other.known and self.session is not None
                and (self.harness, self.session, self.agent)
                == (other.harness, other.session, other.agent))


@dataclass(frozen=True)
class Worker:
    """A claim and how its record ended, `{why, at}`, None while it is open."""

    claim: Claim
    ended: dict | None = None

    def data(self) -> dict:
        one = self.claim
        row = {"role": one.role, "harness": one.harness, "session": one.session,
               "agent": one.agent, "known": one.known, "at": one.at,
               "ended": None if self.ended is None else dict(self.ended)}
        if one.launch is not None:
            row["launch"] = one.launch
        return row


def settled(history: Iterable[Mapping]) -> dict[str, str | None]:
    """Each act's agent as the first `act.agent` written for it gives it, by act id;
    None for the main loop."""
    found: dict[str, str | None] = {}
    for event in history:
        act = event.get("act")
        if event.get("type") == "act.agent" and isinstance(act, str) and act not in found:
            agent = event.get("agent")
            found[act] = agent if isinstance(agent, str) else None
    return found


def _started(event: Mapping, agents: Mapping[str, str | None]) -> dict | None:
    found = event.get("started_in")
    if not isinstance(found, Mapping) or not isinstance(found.get("session"), str):
        return None
    act = found.get("act")
    known = isinstance(act, str) and act in agents
    return {"harness": found.get("harness"), "session": found["session"],
            "agent": agents[act] if known else None, "known": known,
            "at": event.get("at")}


def build_id(state: states.State, build: builds.Build) -> str | None:
    """The id of `build` (its folders' markers'), from its commission; None for a
    commission that recorded none."""
    event = next((one for one in state.history if one.get("n") == build.n), None)
    found = None if event is None else event.get("build")
    return found if isinstance(found, str) else None


def round_started_in(history: Sequence[Mapping]) -> dict | None:
    """Where the round's newest build was started, or None."""
    event = next((one for one in reversed(history)
                  if one.get("type") == "build.commissioned"), None)
    return None if event is None else _started(event, settled(history))


@dataclass(frozen=True)
class _End:
    name: str
    n: int
    at: str | None
    builds: tuple[str, ...]


def _entries(name: str, history: Sequence[Mapping],
             starts: dict[tuple[str, str], dict | None]) -> list:
    """The round's claims and build ends in log order, and each build's start."""
    agents = settled(history)
    open_by_stage: dict[str, str] = {}
    made: list = []
    for event in history:
        kind, stage = event.get("type"), event.get("stage")
        n, at = event.get("n"), event.get("at")
        if kind == "build.commissioned" and isinstance(stage, str):
            build = event.get("build")
            if isinstance(build, str):
                open_by_stage[stage] = build
                starts[(name, build)] = _started(event, agents)
            else:
                open_by_stage.pop(stage, None)
        elif kind in _ENDS_STAGE and isinstance(stage, str) and stage in open_by_stage:
            made.append(_End(name, n, at, (open_by_stage.pop(stage),)))
        elif kind == "round.dropped" and open_by_stage:
            made.append(_End(name, n, at, tuple(open_by_stage.values())))
            open_by_stage.clear()
        elif (kind == "build.claimed" and isinstance(event.get("build"), str)
              and isinstance(event.get("role"), str) and isinstance(stage, str)):
            act = event.get("act")
            known = isinstance(act, str) and act in agents
            launch = event.get("launch")
            made.append(Claim(
                name=name, n=n, at=at, stage=stage, build=event["build"],
                role=event["role"], harness=event.get("harness"),
                session=event.get("session"),
                agent=agents[act] if known else None, known=known,
                launch=launch if isinstance(launch, str) and launch else None))
    return made


def step_claims(history: Sequence[Mapping]) -> list[dict]:
    """The active claim of each round's own step in `history`, in order of last claim.
    A later `step.claimed` for the same step replaces the earlier active claim while
    every claim stays in `history`. Each entry settles its agent via `act.agent` and
    holds no act id."""
    agents = settled(history)
    active: dict[str, dict] = {}
    for event in history:
        if event.get("type") != "step.claimed":
            continue
        step = event.get("step")
        role = event.get("role")
        if not isinstance(step, str) or not step or not isinstance(role, str):
            continue
        act = event.get("act")
        known = isinstance(act, str) and act in agents
        launch = event.get("launch")
        row = {"step": step, "role": role, "harness": event.get("harness"),
               "session": event.get("session"),
               "agent": agents[act] if known else None, "known": known,
               "at": event.get("at")}
        if isinstance(launch, str) and launch:
            row["launch"] = launch
        active.pop(step, None)
        active[step] = row
    return list(active.values())


def claims(name: str, history: Sequence[Mapping]) -> list[Claim]:
    """The claims of the round `name`, whose history is `history`, oldest first."""
    return [one for one in _entries(name, history, {}) if isinstance(one, Claim)]


def _is_commissioner(claim: Claim, start: dict | None) -> bool:
    if start is None or not claim.known:
        return False
    if (claim.harness, claim.session) != (start["harness"], start["session"]):
        return False
    return claim.agent == start["agent"] if start["known"] else claim.agent is None


class Workers:
    """Every build's workers among the logs read, by `(round, build id)`, and each
    build's start."""

    def __init__(self, records: Mapping[tuple[str, str], list[Worker]],
                 starts: Mapping[tuple[str, str], dict | None]) -> None:
        self._records = records
        self._starts = starts

    def of(self, name: str, build: str | None) -> list[dict]:
        """The workers of the build whose id is `build` in the round `name`, newest
        first, as data; none for a build the logs read hold no claim of."""
        if build is None:
            return []
        found = self._records.get((name, build), [])
        return [one.data() for one in reversed(found)]

    def started_in(self, name: str, build: str | None) -> dict | None:
        """Where that build was started, or None."""
        found = None if build is None else self._starts.get((name, build))
        return None if found is None else dict(found)


def _when(entry) -> tuple[str, int, str]:
    """An entry's stable order across logs: time, then its own sequence and round."""
    return (entry.at if isinstance(entry.at, str) else "",
            entry.n if isinstance(entry.n, int) else 0, entry.name)


def read(logs: Mapping[str, Sequence[Mapping]]) -> Workers:
    """Each build's workers and how each one's record ended, from the histories in
    `logs`, by round name. Each round's events are taken in its own order, and the
    rounds' merged by time, their entries' own sequence and round name, so a claim in
    one round moves a worker off a build of another and equal-second reads agree."""
    starts: dict[tuple[str, str], dict | None] = {}
    rounds = [_entries(name, history, starts) for name, history in logs.items()]
    records: dict[tuple[str, str], list[Worker]] = {}
    open_: list[Claim] = []
    ends: dict[Claim, dict] = {}

    def end(claim: Claim, why: str, at: str | None) -> None:
        ends[claim] = {"why": why, "at": at}
        open_.remove(claim)

    for entry in heapq.merge(*rounds, key=_when):
        if isinstance(entry, _End):
            for one in [one for one in open_ if one.key in
                        {(entry.name, build) for build in entry.builds}]:
                end(one, BUILD, entry.at)
            continue
        records.setdefault(entry.key, []).append(entry)
        holders = [one for one in open_ if one.key == entry.key and one.role == entry.role]
        if (_is_commissioner(entry, starts.get(entry.key))
                and any(not one.is_same_agent(entry) for one in holders)):
            ends[entry] = {"why": YIELDED, "at": entry.at}
            continue
        for one in holders:
            end(one, SUPERSEDED, entry.at)
        if entry.known:
            for one in [one for one in open_
                        if one.key != entry.key and one.is_same_agent(entry)]:
                end(one, MOVED, entry.at)
        open_.append(entry)
    made = {key: [Worker(one, ends.get(one)) for one in claims]
            for key, claims in records.items()}
    return Workers(made, starts)


__all__ = ["SUPERSEDED", "YIELDED", "MOVED", "BUILD", "WHYS", "READS", "Claim", "Worker",
           "Workers", "settled", "claims", "step_claims", "build_id", "round_started_in",
           "read"]
