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

**In words.** Every view says a build's level by `words` and leaves it out by
`is_plain`: a build is plain when it has no level on record and no urgent mark, or when
its `as_set` stands it at the plain level (`side` `plain`) at rank 0, whatever its kind.
Its words are the level's name with its kind and rank in brackets, `critical (kind
red-main, rank 2)`, each left out when none is on record or the rank is 0; a build
marked urgent before levels reads `urgent (marked before levels)`. `of_build` gives the
facts those two read of a stage's open build, `kept_words` what a recorded level keeps
once the config no longer agrees, and `items` the open builds that are not plain and the
kinds the round's standing rulings open, as the index keeps them for the list.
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
#: The words of a build marked urgent before levels.
OLD_URGENT_WORDS = "urgent (marked before levels)"
#: Before a kind's name, the id of the index row of a kind a ruling of the round opens,
#: as the ruling's item names it (`corrections.KIND`).
KIND_RULED = "kind:"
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


def words(name: str | None, kind: str | None = None, rank: int = 0, *,
          old_urgent: bool = False) -> str:
    """A build's level in words, the same in every view: its name, then its kind and its
    rank in brackets, `critical (kind red-main, rank 2)`, the kind left out when none is
    on record, the rank when it is 0 and the brackets when both are; for a build marked
    urgent before levels (`old_urgent`), `urgent (marked before levels)`."""
    if old_urgent:
        return OLD_URGENT_WORDS
    said = [*([f"kind {kind}"] if kind else []), *([f"rank {rank}"] if rank else [])]
    return f"{name} ({', '.join(said)})" if said else str(name)


def is_plain(name: str | None, as_set: dict | None, rank: int = 0, *,
             old_urgent: bool = False) -> bool:
    """Whether a build is plain, so that no view says its level: it has no level on
    record (`name` None) and no urgent mark from before levels, or its `as_set` stands
    it at the plain level (`side` `plain`) and its rank is 0, whatever its kind. Nothing
    here reads a level's name."""
    if old_urgent:
        return False
    if name is None:
        return True
    return (as_set or {}).get("side") == PLAIN and not rank


def of_build(state: states.State, stage: str) -> dict | None:
    """What the views read of the level of the stage's open build (`open_build`): None
    for a stage with none; else `{"level", "kind", "rank", "as_set", "old_urgent",
    "record"}`, the newest level line (`recorded`) as `record` and its fields, `level`
    None with none on record, and `old_urgent` true for a build marked urgent with no
    level on record (`queue_log.urgent_by`)."""
    if open_build(state, stage) is None:
        return None
    return reading(recorded(state, stage), queue_log.urgent_by(state, stage))


def reading(record: dict | None, urgent_by: str | None) -> dict:
    """`of_build`'s facts from a build's newest level line (`record`, None with none) and
    who marked it urgent (`urgent_by`, None when no mark counts)."""
    record = None if record is None else dict(record)
    rank = (record or {}).get("rank", 0)
    return {"level": None if record is None else record.get("level"),
            "kind": None if record is None else record.get("kind"),
            "rank": rank if isinstance(rank, int) and not isinstance(rank, bool) else 0,
            "as_set": dict((record or {}).get("as_set") or {}),
            "old_urgent": record is None and urgent_by is not None, "record": record}


def plain_facts(facts: dict | None) -> bool:
    """`is_plain` of what `of_build` or `reading` gives; a stage with no open build is
    plain."""
    return facts is None or is_plain(facts["level"], facts["as_set"], facts["rank"],
                                     old_urgent=facts["old_urgent"])


def facts_words(facts: dict, middle: str) -> str:
    """`words` of what `of_build` or `reading` gives; `middle` is the plain level's name,
    which a build with no level on record reads."""
    return words(facts["level"] or middle, facts["kind"], facts["rank"],
                 old_urgent=facts["old_urgent"])


def kept_words(levels: tuple[Level, ...], record: dict) -> str | None:
    """What a recorded level keeps when the config no longer agrees with it, in the words
    `changed_notes` prints: `no longer configured; kept as set: batched, before normal`,
    or `now declares other values; kept as set: ...`; None while the level is configured
    as it was set."""
    name = record.get("level")
    as_set = record.get("as_set") or {}
    kept = (f"kept as set: {as_set.get('runs')}, "
            f"{_side_words(as_set.get('side'), plain(levels).name)}")
    level = next((one for one in levels if one.name == name), None)
    if level is None:
        return f"no longer configured; {kept}"
    if (level.runs != as_set.get("runs")
            or level.lands_while_paused != bool(as_set.get("lands_while_paused"))
            or side(levels, name) != as_set.get("side")):
        return f"now declares other values; {kept}"
    return None


def items(state: states.State):
    """The rows the index keeps of the round's levels, as `(id, body)`: each stage whose
    open build is not plain (`is_plain`), under its id, its body `{"level", "kind",
    "rank", "old_urgent", "runs"}` (`runs` as its `as_set` says, None with no level),
    with `parked_by` when the project's park owns the line;
    then each kind a standing `kind:KIND` ruling of the round opens
    (`corrections.KIND`; one replaced or taken back left out), under its name after
    `kind:`, its body the ruling's id."""
    from .corrections import KIND, stands

    for stage in dict.fromkeys(one.stage for one in builds.builds(state)):
        facts = of_build(state, stage)
        if plain_facts(facts):
            continue
        row = {"level": facts["level"], "kind": facts["kind"],
               "rank": facts["rank"], "old_urgent": facts["old_urgent"],
               "runs": facts["as_set"].get("runs") if facts["level"] else None}
        parked_by = (facts["record"] or {}).get("parked_by")
        if parked_by is not None:
            row["parked_by"] = parked_by
        yield stage, row
    ruled: dict[str, str] = {}
    for ruling in state.rulings:
        rules = str(ruling.rules or "")
        if rules.startswith(KIND) and rules[len(KIND):] and stands(ruling):
            ruled.setdefault(rules[len(KIND):], str(ruling.id))
    for kind, ruling_id in ruled.items():
        yield KIND_RULED + kind, {"ruling": ruling_id}


def changed_notes(settings) -> list[str]:
    """One line for each open build whose recorded level is no longer configured, or
    now declares other values than it was set with. A round whose log can't be read, or
    was written by a newer rounds, is left out; nothing here refuses."""
    from . import folders, index, log
    from .errors import RoundsError

    levels = configured(settings)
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
                kept = kept_words(levels, record)
                if kept is not None:
                    gone = side(levels, record.get("level")) is None
                    lines.append(f"note: {summary.name} {stage} is at level "
                                 f"{record.get('level')}, which {'is ' if gone else ''}"
                                 f"{kept}")
    return lines


def _side_words(kept: str | None, middle: str) -> str:
    return f"{kept} {middle}" if kept in (BEFORE, AFTER) else f"at {middle}"


__all__ = ["AFTER", "BEFORE", "KIND_RULED", "LEVEL", "Level", "OLD_URGENT_WORDS", "PLAIN",
           "UNANSWERED_DEFAULT", "below", "build_levels", "changed_notes", "configured",
           "facts_words", "is_plain", "items", "kept_words", "of_build", "open_build",
           "placed", "plain", "plain_facts", "reading", "recorded", "side", "stage_level",
           "words"]
