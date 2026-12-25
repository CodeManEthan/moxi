"""The kind of a build the self-start commissions, and the words that say where it came
from.

**The order.** `choose` goes through three sources and gives the first kind that can be
given: the kind a lead set ahead for the stage (`stage`: the newest `stage.start_set` of
it that names one, `ahead`, from `mark ROUND B<n> --start-kind KIND`), else the round's
kind (`round`: `level_asks.round_kind`), else the round setting `start_kind` read for the
round's home project (`config`). Only a start kind set ahead carries what it unblocks and
the lead's reason.

**Passed over.** A kind is passed over for the next one when it is not configured, when
it has no configured level (`level_asks.round_kind` gives none for the round's kind),
when one of its guards refuses it for the stage (`kind_guards.refusals`, the first
reason), or when a guard raises `RoundsError` because something can't be read (its
reason). Each passed over is kept as `{"kind", "from", "why"}`. The rule on a kind at
another level than the round's kind is not run here: no lead is there to give a reason,
and the words say where the kind came from. When none can be given the build has no
kind and goes in at the plain level. Settings with no `kinds` table give no kind,
nothing passed over and no words.

**The words.** `words` says it in one line, for the commission block and the line told
to the round's lead: the kind, where it came from, what was passed over and why, and
the mark that changes it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from . import kind_guards, level_asks, levels
from . import settings as own
from . import state as states
from .errors import RoundsError

#: The event that records what the lead gave ahead for a stage's self-start.
EVENT = "stage.start_set"
#: The round setting that names the kind when nothing else does.
SETTING = "start_kind"

#: Where a start kind came from, as `build.commissioned` records it in `kind_from`.
STAGE = "stage"
ROUND = "round"
CONFIG = "config"

#: Each source in words.
SAID = {STAGE: "the start kind set ahead", ROUND: "the round's kind",
        CONFIG: "the configured start kind"}

#: Why a kind gone from config is passed over.
NOT_CONFIGURED = "it is not configured"
#: Why a kind with no configured level is passed over.
NO_LEVEL = "it has no configured level"


@dataclass(frozen=True)
class Ahead:
    """The start kind a lead set ahead for a stage: its `kind`, what it `unblocks`, the
    lead's `reason`, and the pointer `record` where that was said."""

    kind: str
    unblocks: str | None = None
    reason: str | None = None
    record: str | None = None


@dataclass(frozen=True)
class Chosen:
    """The kind `choose` gives: `kind` (None when none can be given), with its `unblocks`
    and `reason` (only a start kind set ahead has either), `came_from` (`STAGE`, `ROUND`
    or `CONFIG`, None with no kind), and every kind `passed_over`, each `{"kind",
    "from", "why"}`."""

    kind: str | None = None
    unblocks: str | None = None
    reason: str | None = None
    came_from: str | None = None
    passed_over: tuple[dict, ...] = ()


def ahead(state: states.State, stage: str) -> Ahead | None:
    """What the newest `stage.start_set` of the stage says of its kind; None when it
    names none."""
    newest = None
    for event in state.history:
        if event.get("type") == EVENT and event.get("stage") == stage:
            newest = event
    if newest is None or not newest.get("kind"):
        return None
    return Ahead(kind=str(newest["kind"]), unblocks=newest.get("unblocks"),
                 reason=newest.get("reason"), record=newest.get("record"))


def configured_kinds(settings) -> dict[str, kind_guards.Kind] | None:
    """The configured kinds, or None for settings with no `kinds` table."""
    # Settings from a load has no .get; a test's partial dict may have no kinds key.
    try:
        table = settings["kinds"]
    except (KeyError, TypeError):
        return None
    if not hasattr(table, "items") or not table:
        return None
    return kind_guards.configured(settings)


def setting(settings, project: str) -> str | None:
    """The round setting `start_kind` for a round whose home is `project`; None where the
    settings hold none."""
    try:
        value = own.round_setting(settings, project, SETTING)
    except (KeyError, TypeError):
        return None
    return value if isinstance(value, str) and value else None


def choose(state: states.State, stage: str, *, name: str, project: str, settings,
           env=None) -> Chosen:
    """The kind the self-start gives the stage `stage` of the round `name`, whose home is
    `project`, read from `state`: the first of the three sources that can be given."""
    kinds = configured_kinds(settings)
    if kinds is None:
        return Chosen()
    configured = levels.configured(settings)
    set_ahead = ahead(state, stage)
    given = level_asks.round_kind(state, configured=configured, kinds=kinds)
    sources = [(STAGE, None if set_ahead is None else set_ahead.kind, set_ahead),
               (ROUND, None if given is None else given.kind, None),
               (CONFIG, setting(settings, project), None)]
    passed: list[dict] = []
    for came_from, kind, with_it in sources:
        if kind is None:
            continue
        unblocks = None if with_it is None else with_it.unblocks
        why = _why_not(kind, came_from, kinds=kinds, given=given, name=name, state=state,
                       stage=stage, unblocks=unblocks, settings=settings, env=env)
        if why is not None:
            passed.append({"kind": kind, "from": came_from, "why": why})
            continue
        return Chosen(kind=kind, unblocks=unblocks,
                      reason=None if with_it is None else with_it.reason,
                      came_from=came_from, passed_over=tuple(passed))
    return Chosen(passed_over=tuple(passed))


def _why_not(kind: str, came_from: str, *, kinds: dict[str, kind_guards.Kind],
             given: level_asks.RoundKind | None, name: str, state: states.State,
             stage: str, unblocks: str | None, settings, env) -> str | None:
    """Why `kind` can't be given to the stage, or None when it can."""
    known = kinds.get(kind)
    if known is None:
        return NOT_CONFIGURED
    if came_from == ROUND and given is not None and given.level is None:
        return NO_LEVEL
    if known.level not in {one.name for one in levels.configured(settings)}:
        return NO_LEVEL
    try:
        unmet = kind_guards.refusals(kind, name=name, state=state, stage=stage,
                                     unblocks=unblocks, settings=settings, env=env)
    except RoundsError as exc:
        return exc.reason
    return unmet[0].reason if unmet else None


def mark(name: str, stage: str, *, builder: str | None = None) -> str:
    """The mark that gives the build of `stage` its kind, after the word that leads into
    it: ` with` and the command; with `builder`, the name the build was commissioned to,
    who runs it as well, since a builder never changes its own build's level
    (`kind_guards.change`), so the command carries `--as NAME`."""
    command = f"moxi rounds mark {name} {stage} --kind KIND --reason TEXT"
    if builder is None:
        return f" with {command}"
    return (f" (as NAME: the operator or a lead other than {builder}, its builder) with "
            f"{command} --as NAME")


def words(name: str, stage: str, *, kind: str | None, came_from: str | None,
          passed_over: Iterable[Mapping] = (), builder: str | None = None) -> str | None:
    """The kind of a self-started build in one line: the kind and where it came from,
    what was passed over and why, and the mark that changes it; with no kind, what was
    passed over and the mark that gives one. With `builder`, the mark says who runs it
    (`mark`). None when there is nothing to say: a kind the self-start did not choose,
    or no kind with nothing passed over."""
    over = "; ".join(f"kind {one.get('kind')}, {SAID.get(one.get('from'), one.get('from'))}: "
                     f"{one.get('why')}" for one in passed_over)
    given = mark(name, stage, builder=builder)
    if kind is None:
        return None if not over else f"no kind (passed over: {over}); give it one{given}"
    if came_from not in SAID:
        return None
    head = f"kind {kind}: {SAID[came_from]}"
    if over:
        head = f"{head} (passed over: {over})"
    return f"{head}; change it{given}"


__all__ = [
    # keep-sorted start
    "Ahead",
    "CONFIG",
    "Chosen",
    "EVENT",
    "NOT_CONFIGURED",
    "NO_LEVEL",
    "ROUND",
    "SAID",
    "SETTING",
    "STAGE",
    "ahead",
    "choose",
    "configured_kinds",
    "mark",
    "setting",
    "words",
    # keep-sorted end
]
