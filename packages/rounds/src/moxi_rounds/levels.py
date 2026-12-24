"""The urgency levels and what each declares, and the level a stage's open build is at.

The levels are configuration: `[levels]` in rounds' config, each `[levels.<name>]`
declaring its `order`, how its builds run (`runs`: `alone`, `batched` or `never`),
`lands_while_paused`, `asks`, `unanswered` and `plain`; the checks of the table are
`settings._check_levels`. Nothing here reads a level's name to decide anything: every
answer comes from what a level declares. `configured()` gives the levels in order,
`plain()` the one plain level, `below()` the level a build takes while the operator's
answer to a level that asks is not on record, and `side()` where a level stands against
the plain one.

A build's level is on record as the newest `build.level` line of its stage after its
commission, which keeps the level's name and, beside it, `as_set`: what the level
declared when it was set (`runs`, `lands_while_paused`, `side`). Every reader takes those
three from the record, never from the config, so a config edit never moves an open
build across a side, into a batch or out of the never level. `build_levels()` reads,
for each stage asked, the level its open build is at, by one rule for a build marked
urgent before levels (`queue_log.urgent_by`): it is old urgent while it has no level on
record, and once a level is on record the level is all that is read; a stage with no
open build that a park mark covers (`on_hold.of`) is at the level that never runs,
unless its build finished (`on_hold.finished`). `changed_notes()`
names every open build whose recorded level is gone from the config or now declares
other values; `settings.check_text` prints them under `moxi config rounds check`.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import builds, queue_log
from . import settings as own
from . import state as states

#: The event that records a build's level.
LEVEL = queue_log.LEVEL
#: Where a level stands against the plain level, by order.
BEFORE, PLAIN, AFTER = "before", "plain", "after"
#: The `unanswered` a level that asks and sets none reads.
UNANSWERED_DEFAULT = "below"
#: How far from the plain level's order a level stands whose recorded name is no longer
#: configured on its recorded side: at the edge of that side, next to the plain level.
_EDGE = {BEFORE: -0.5, PLAIN: 0.0, AFTER: 0.5}


@dataclass(frozen=True)
class Level:
    """One configured level, as `[levels.<name>]` declares it, defaults filled in:
    `unanswered` is None on a level that doesn't ask, and `below` on one that asks and
    sets none."""

    name: str
    order: int
    runs: str
    lands_while_paused: bool
    asks: bool
    unanswered: str | None
    plain: bool
    doc: str

    def row(self) -> dict:
        """The level as the read API gives it."""
        return {"name": self.name, "order": self.order, "runs": self.runs,
                "plain": self.plain, "asks": self.asks, "doc": self.doc}


def configured(settings=None) -> tuple[Level, ...]:
    """The levels `settings` (what `settings.load()` gives, read now when left out)
    configures, in order."""
    table = (own.load() if settings is None else settings)["levels"]
    found = []
    for name, spec in table.items():
        asks = bool(spec.get("asks", False))
        found.append(Level(
            name=name, order=spec["order"], runs=spec["runs"],
            lands_while_paused=bool(spec.get("lands_while_paused", False)), asks=asks,
            unanswered=spec.get("unanswered", UNANSWERED_DEFAULT) if asks else None,
            plain=bool(spec.get("plain", False)), doc=spec.get("doc", "")))
    return tuple(sorted(found, key=lambda level: level.order))


def plain(levels: tuple[Level, ...]) -> Level:
    """The plain level: the level of a build nothing sets one for. The config's check
    holds exactly one."""
    return next(level for level in levels if level.plain)


def below(levels: tuple[Level, ...]) -> Level:
    """The level a build takes at once while the operator's answer to a level that asks
    is not on record, under `unanswered = "below"`: the highest batched level that
    doesn't ask. The plain level never asks, so there always is one."""
    return next(level for level in levels if level.runs == "batched" and not level.asks)


def side(levels: tuple[Level, ...], name: str) -> str | None:
    """Where the level `name` stands against the plain level: `before`, `plain` or
    `after`; None when no level of that name is configured."""
    level = next((one for one in levels if one.name == name), None)
    if level is None:
        return None
    middle = plain(levels).order
    return BEFORE if level.order < middle else PLAIN if level.order == middle else AFTER


def open_build(state: states.State, stage: str) -> builds.Build | None:
    """The stage's open build: its current build, in an open round, from its commission
    until it lands (`queue.landed`) or ends (its finish or drop on record); None when the
    stage has none. Both a recorded level and an urgent mark are read only from it."""
    build = builds.current(state, stage)
    if build is None or build.ended is not None or state.status != states.OPEN:
        return None
    for event in state.history:
        if (event.get("type") == queue_log.LANDED and event.get("stage") == stage
                and event["n"] > build.n):
            return None
    return build


def recorded(state: states.State, stage: str) -> dict | None:
    """The newest `build.level` line of the stage's open build (`open_build`); None for a
    stage with no open build or a build with no level on record."""
    build = open_build(state, stage)
    if build is None:
        return None
    found = None
    for event in state.history:
        if (event.get("type") == LEVEL and event.get("stage") == stage
                and event["n"] > build.n):
            found = event
    return found


def placed(levels: tuple[Level, ...], record: dict) -> dict:
    """A recorded level as every reader takes it: its `level`, the `as_set` it was
    recorded with, its `rank`, and its `order`: the configured order while the name is
    still configured on its recorded side, else the edge of that side next to the plain
    level. `configured` says which."""
    name = record.get("level")
    as_set = dict(record.get("as_set") or {})
    kept = as_set.get("side")
    here = side(levels, name)
    still = here is not None and (kept is None or here == kept)
    if still:
        order = next(level.order for level in levels if level.name == name)
    else:
        order = plain(levels).order + _EDGE.get(kept, 0.0)
    rank = record.get("rank", 0)
    return {"level": name, "as_set": as_set, "order": order,
            "rank": rank if isinstance(rank, int) and not isinstance(rank, bool) else 0,
            "configured": still, "old_urgent": False}


def stage_level(state: states.State, stage: str,
                levels: tuple[Level, ...]) -> dict | None:
    """The level the stage's open build is at (`build_levels` gives one per stage):
    its recorded level; else, for a build marked urgent before levels, the plain level
    at rank 0 with `old_urgent` true; else None."""
    if open_build(state, stage) is None:
        return None
    record = recorded(state, stage)
    if record is not None:
        return placed(levels, record)
    if queue_log.urgent_by(state, stage) is None:
        return None
    middle = plain(levels)
    return {"level": middle.name,
            "as_set": {"runs": middle.runs,
                       "lands_while_paused": middle.lands_while_paused, "side": PLAIN},
            "order": middle.order, "rank": 0, "configured": True, "old_urgent": True}


def build_levels(stages, *, settings=None) -> list[dict | None]:
    """For each `(round, stage)` of `stages`, the level its open build is at
    (`stage_level`), in the order asked; for a stage with no open build that a park mark
    covers, its own or its project's (`on_hold.of`), the configured level that never
    runs, at rank 0, as for a stage with no build yet or whose build was dropped. A stage
    whose build finished (`on_hold.finished`, as the list reads it) is at none, whatever
    mark covers it. Reads each round once; raises as `showing.show` does for a round that
    can't be read, and its project's log's `Unreadable` when an answer needs it."""
    from . import on_hold, showing

    settings = own.load() if settings is None else settings
    levels = configured(settings)
    shown: dict[str, object] = {}
    answers: list[dict | None] = []
    for name, stage in stages:
        if name not in shown:
            found = showing.show(name, settings=settings, refresh=False)
            if found.unreadable is not None:
                raise found.unreadable
            shown[name] = found
        found = shown[name]
        state = found.state
        if open_build(state, stage) is not None or state.status != states.OPEN:
            answers.append(stage_level(state, stage, levels))
            continue
        if on_hold.finished(state, stage):
            answers.append(None)
            continue
        if stage not in state.hold_marks and found.register_unreadable is not None:
            raise found.register_unreadable
        hold = on_hold.of(state, found.register, stage)
        if hold is None:
            answers.append(None)
            continue
        never = next(level for level in levels if level.runs == on_hold.NEVER)
        answers.append({"level": never.name,
                        "as_set": {"runs": never.runs,
                                   "lands_while_paused": never.lands_while_paused,
                                   "side": side(levels, never.name)},
                        "order": never.order, "rank": 0, "configured": True,
                        "old_urgent": False})
    return answers


def changed_notes(settings) -> list[str]:
    """One line for each open build whose recorded level is no longer configured, or
    now declares other values than it was set with. A round whose log can't be read, or
    was written by a newer rounds, is left out; nothing here refuses."""
    from . import folders, index, log
    from .errors import RoundsError

    levels = configured(settings)
    by_name = {level.name: level for level in levels}
    lines: list[str] = []
    try:
        homes = folders.homes(settings)[0]
    except (RoundsError, OSError):
        return lines
    for home in homes:
        try:
            summaries = index.rounds(home.project, home.rounds_dir)
        except (RoundsError, OSError):
            continue
        for summary in summaries:
            if summary.unreadable is not None or summary.status != states.OPEN:
                continue
            try:
                state = states.fold(log.read_round(log.round_log(summary.log_dir)))
            except (RoundsError, OSError):
                continue
            for stage in dict.fromkeys(one.stage for one in builds.builds(state)):
                record = recorded(state, stage)
                if record is None:
                    continue
                name = record.get("level")
                as_set = record.get("as_set") or {}
                kept = (f"kept as set: {as_set.get('runs')}, "
                        f"{_side_words(as_set.get('side'), plain(levels).name)}")
                level = by_name.get(name)
                if level is None:
                    lines.append(f"note: {summary.name} {stage} is at level {name}, which "
                                 f"is no longer configured; {kept}")
                elif (level.runs != as_set.get("runs")
                      or level.lands_while_paused != bool(as_set.get("lands_while_paused"))
                      or side(levels, name) != as_set.get("side")):
                    lines.append(f"note: {summary.name} {stage} is at level {name}, which "
                                 f"now declares other values; {kept}")
    return lines


def _side_words(kept: str | None, middle: str) -> str:
    return f"{kept} {middle}" if kept in (BEFORE, AFTER) else f"at {middle}"


__all__ = ["AFTER", "BEFORE", "LEVEL", "Level", "PLAIN", "UNANSWERED_DEFAULT", "below",
           "build_levels", "changed_notes", "configured", "open_build", "placed", "plain",
           "recorded", "side", "stage_level"]
