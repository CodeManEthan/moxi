"""What a session works on, as Home's facts say it: the open build a session holds, and
the open rounds a lead leads. Worked out purely from what a gather of rounds' page
holds; nothing here reads a file or writes.

**A round's work** (`of_part`) is read from one open round's part: its builds as
`build_count.builds_of` gives them from the round's history, and of each one that has
not ended its id (`workers.build_id`), the step the page's strip has it on
(`board.build_on`) and what it is doing (`right_now.build_facts`), with its unfinished
design (`right_now.design_of`) and the round's lead as `Part.lead` gives it (its own, else its
project's), spelled as recorded. A round whose history `builds_of` can't read (an
event's time that does not read) gives None, and nothing of it is said. The gather
keeps it beside the round's part, so a round's history is gone over again only when its
part is made again.

**The work** (`work`) is worked out at each gather, since the queue and the time move:
each open build's step (`build_count.step_of`, with the `(round, stage)` of each member
of its repo's queue and `QUIET_HOURS`), and from those one entry per key,
`{key, text, round, column, stage}`, `round`, `column` and `stage` null where they don't
apply:

- **A session that holds an open build**, keyed by its claim, `<harness>/<session id>`:
  a worker of the build (`Workers.of`, with the gather's workers of every round read)
  whose record has not ended, that names a harness and a session, and whose `agent` is
  null. A claim a subagent is known to have made is not its session's work. `text` is
  `billing-export B3 · building`: the round's slug, the stage and its step; `column` is
  the step the build is on and `stage` its stage. A session with several such claims
  shows the newest.
- **A lead**, keyed `@<name>`: `text` is `billing-export · 2 builds`, the round's slug
  and how many of its builds have not ended and are not `quiet` (`1 build`; with none,
  the slug alone), with the round. A name that leads several open rounds has one key:
  of its rounds, those with such a build, or all of them when none has one. One left
  reads as above; more read `3 rounds · 5 builds` (no builds: `3 rounds`), with no round.

The claims come first, by key, then the leads, by key. A claim's key never starts with
`@`, so the two never meet.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import board, build_count, builds, right_now, stretches, workers

#: What a lead's key starts with.
LEAD_MARK = "@"


@dataclass(frozen=True)
class OpenBuild:
    """One build of a round that has not ended: as `build_count` reads it (`build`), its
    id from its commission (`build_id`, None where it recorded none), the step it is
    on (`column`, None where the round's own reading of its builds holds no such
    build) and what it is doing (`facts`)."""

    build: build_count.Build
    build_id: str | None
    column: str | None
    facts: right_now.BuildFacts


@dataclass(frozen=True)
class RoundWork:
    """One open round's work: its name, project and slug, its lead's name (None with no
    lead), its builds that have not ended, oldest first, and its design while that is not
    finished (`design`)."""

    name: str
    project: str
    slug: str
    lead: str | None
    builds: tuple[OpenBuild, ...]
    design: right_now.DesignFacts | None


def of_part(part_: board.Part, items: board.Items) -> RoundWork | None:
    """The work of the open round `part_`, with its operator's items `items`; None for one
    whose history `builds_of` can't read."""
    state = part_.state
    try:
        made, _spans = build_count.builds_of(part_.name, state.history,
                                             project_lead=part_.found.project_lead)
    except ValueError:
        return None
    current = {(one.stage, one.n): one for one in builds.builds(state)}
    open_ = []
    histories = stretches.by_build(state.history)
    for one in made:
        if one.ended is not None:
            continue
        found = current.get((one.stage, one.n))
        open_.append(OpenBuild(
            one, None if found is None else workers.build_id(state, found),
            None if found is None else board.build_on(part_, found)["step"],
            right_now.build_facts(part_, one, histories[one.n], items)))
    lead = part_.lead
    return RoundWork(part_.name, part_.found.project, part_.found.slug,
                     None if lead is None else lead["name"], tuple(open_),
                     right_now.design_of(part_))


def _builds_word(count: int) -> str:
    return f"{count} build{'' if count == 1 else 's'}"


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def work(rounds: Iterable[RoundWork], known: workers.Workers,
         members: Mapping[str, Iterable[tuple[str, str]]], now: datetime) -> list[dict]:
    """What each session and each lead works on at `now`, from the open rounds' work
    `rounds`, the workers of every round read (`known`) and, by repo, the
    `(round, stage)` of each member of its queue (`members`)."""
    quiet_after = timedelta(hours=build_count.QUIET_HOURS)
    queued = {repo: set(found) for repo, found in members.items()}
    claims: dict[str, tuple[tuple, dict]] = {}
    led: dict[str, list[tuple[RoundWork, int]]] = {}
    for one in rounds:
        live = 0
        for held in one.builds:
            build = held.build
            word = build_count.step_of(build, queued.get(build.repo or "", set()), now,
                                       quiet_after)
            live += word != build_count.QUIET
            for worker in known.of(one.name, held.build_id):
                harness, session = _text(worker["harness"]), _text(worker["session"])
                if (worker["ended"] is not None or harness is None or session is None
                        or worker["agent"] is not None):
                    continue
                key = f"{harness}/{session}"
                order = (worker["at"] or "", one.name, build.stage)
                if key not in claims or order > claims[key][0]:
                    claims[key] = (order, {
                        "key": key, "text": f"{one.slug} {build.stage} · {word}",
                        "round": one.name, "column": held.column, "stage": build.stage})
        if one.lead:
            led.setdefault(one.lead, []).append((one, live))
    made = [entry for _key, (_order, entry) in sorted(claims.items())]
    for name, found in sorted(led.items()):
        chosen = [pair for pair in found if pair[1]] or found
        total = sum(live for _one, live in chosen)
        if len(chosen) == 1:
            [(one, live)] = chosen
            text = f"{one.slug} · {_builds_word(live)}" if live else one.slug
            where = one.name
        else:
            text = f"{len(chosen)} rounds" + (f" · {_builds_word(total)}" if total else "")
            where = None
        made.append({"key": f"{LEAD_MARK}{name}", "text": text, "round": where,
                     "column": None, "stage": None})
    return made


__all__ = [
    # keep-sorted start
    "LEAD_MARK",
    "OpenBuild",
    "RoundWork",
    "of_part",
    "work",
    # keep-sorted end
]
