"""The guards a build's kind runs before anything is written of it.

A kind (`[kinds.<name>]` in rounds' config, checked by `settings._check_kinds`) gives a
build its level and declares the guards it runs. Each guard attaches to what a kind
declares, never to its name:

- `needs_target_red`: the repo of the build lands through its queue, and the lander's
  newest read of the target's full run is red (`target_red`).
- `names_unblocked`: the build names what it unblocks, `B<n>`, `Q<n>`, `<round>:B<n>` or
  `<round>:Q<n>`, and that stage or question is there, still open and not the build's own
  stage (`unblocked`); a kind that doesn't declare it names nothing, and is refused one.
- `unblocks_level = L`: what it names stands at L or higher: a named build's level, or for
  a question, the level of a build of a stage it holds (`unblocked`).
- `needs_ruling`: the round's log holds a ruling `kind:<name>` that stands (`ruled`).

Beside those, any kind must be configured (`unknown`), a change of a build's kind, level
or rank needs a reason and is not the build's own builder's (`change`), and a rank is a
whole number from `settings.RANK_MIN` to `settings.RANK_MAX` (`rank`). Each guard gives
an `Unmet`, saying what is wrong and the fix, or nothing; `refusals` runs every guard a
kind declares and gives all that don't hold, and `run` raises them as one `Refused`.

`red_target_fix` gives the sentence the lander's notices of a red target say of its fix:
the kinds that declare `needs_target_red`; with none, those whose level runs alone; with
none of those, those of the first level in order that a kind gives; each `--kind NAME
(LEVEL)`, in the config's order, and the `mark` that gives an open build the first.

A level that asks the operator is not a guard here: what it asks, and what a build does
until the answer is on record, is the level's own declaration (`levels.Level`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import builds, levels, queue_file, questions
from . import settings as own
from . import state as states
from .errors import Refused, RoundsError, Unmet

#: The item of a ruling that opens a kind that `needs_ruling` to a round's builds.
RULING_PREFIX = "kind:"
#: What a kind that `names_unblocked` names: a stage or a question, of this round or
#: of another, `<project>/<slug>:`.
_UNBLOCKS = re.compile(r"(?:(?P<holder>[^:\s]+):)?(?P<item>(?P<letter>[BQ])[1-9][0-9]*)")
_UNBLOCKS_FORMS = "B<n>, Q<n>, <round>:B<n> or <round>:Q<n>"


@dataclass(frozen=True)
class Kind:
    """One configured kind, as `[kinds.<name>]` declares it, defaults filled in."""

    name: str
    level: str
    doc: str
    rank: int
    needs_target_red: bool
    needs_ruling: bool
    names_unblocked: bool
    unblocks_level: str | None


def configured(settings=None) -> dict[str, Kind]:
    """The kinds `settings` (what `settings.load()` gives, read now when left out)
    configures, by name, in the order the config writes them."""
    table = (own.load() if settings is None else settings)["kinds"]
    return {name: Kind(
        name=name, level=spec["level"], doc=spec.get("doc", ""), rank=spec.get("rank", 0),
        needs_target_red=bool(spec.get("needs_target_red", False)),
        needs_ruling=bool(spec.get("needs_ruling", False)),
        names_unblocked=bool(spec.get("names_unblocked", False)),
        unblocks_level=spec.get("unblocks_level")) for name, spec in table.items()}


def listed(kinds: dict[str, Kind]) -> str:
    """The kinds `kinds` holds, in its order, each with its level and its doc, as a
    refusal lists them."""
    return ", ".join(f"{kind.name} ({kind.level})" + (f": {kind.doc}" if kind.doc else "")
                     for kind in kinds.values())


def red_target_fix(settings) -> str | None:
    """The sentence the notices of a red target say of its fix: commission it with a
    kind for it, or mark an open build with one. The kinds are those that declare
    `needs_target_red`; with none, those whose level runs alone; with none of those,
    those of the first level in order that a kind gives. The `mark` line includes
    `--unblocks` when its kind declares `names_unblocked`. None with no kinds in
    `settings`."""
    kinds = configured(settings) if settings is not None and "kinds" in settings else {}
    if not kinds:
        return None
    found = [kind for kind in kinds.values() if kind.needs_target_red]
    if not found:
        table = levels.configured(settings) if "levels" in settings else ()
        alone = {level.name for level in table if level.runs == queue_file.ALONE}
        found = [kind for kind in kinds.values() if kind.level in alone]
        if not found:
            given = {kind.level for kind in kinds.values()}
            first = next((level.name for level in table if level.name in given),
                         next(iter(kinds.values())).level)
            found = [kind for kind in kinds.values() if kind.level == first]
    said = [f"--kind {kind.name} ({kind.level})" for kind in found]
    either = said[0] if len(said) == 1 else f"{', '.join(said[:-1])} or {said[-1]}"
    unblocks = " --unblocks ITEM" if found[0].names_unblocked else ""
    return (f"Commission the fix with {either}, or give it to a build that is open: "
            f"moxi rounds mark ROUND B<n> --kind {found[0].name}{unblocks} --reason TEXT.")


def unknown(name: str, kinds: dict[str, Kind]) -> Unmet | None:
    """Refuses a kind `kinds` doesn't hold, listing the ones it does."""
    if name in kinds:
        return None
    return Unmet(f"no kind {name}; the kinds are: {listed(kinds)}", "give one of them")


def target_red(kind: Kind, repo: str | None, *, settings, env=None) -> Unmet | None:
    """For a kind that `needs_target_red`: refuses unless the lander's newest read of
    `repo`'s target is red. A repo that lands by finish has no lander to read it, and a
    target no full run was read on yet is not known red; both are refused."""
    if not kind.needs_target_red:
        return None
    other = "give another kind"
    if repo is None:
        return Unmet(f"kind {kind.name} needs its build's target red, and the stage is "
                     "built in no repo", other)
    if own.build_setting(settings, repo, "land") != own.LAND_QUEUE:
        return Unmet(f"kind {kind.name} needs {repo}'s target red, and {repo} lands each "
                     "build by its own finish, with no lander to read its target", other)
    target = own.build_setting(settings, repo, "into") or "its target"
    queue = queue_file.read(repo, env)
    if not queue.mains:
        return Unmet(f"kind {kind.name} needs {repo}'s target red, and the lander has "
                     f"read no full run of {target} yet", other)
    if queue.is_target_red():
        return None
    newest = queue.mains[-1]
    head = str(newest.get("head") or "")[:7]
    which = f" at commit {head}" if head else ""
    return Unmet(f"kind {kind.name} needs {repo}'s target red, and the lander's newest read "
                 f"of {target} is {newest.get('event')}{which}", other)


def ruled(kind: Kind, *, name: str, state: states.State) -> Unmet | None:
    """For a kind that `needs_ruling`: refuses unless the round's log holds a ruling
    `kind:<name>` that was neither replaced nor taken back."""
    if not kind.needs_ruling:
        return None
    item = f"{RULING_PREFIX}{kind.name}"
    if any(ruling.rules == item and ruling.replaced_by is None
           and ruling.revoked_by is None for ruling in state.rulings):
        return None
    return Unmet(f"kind {kind.name} needs the operator's ruling that makes {name} a "
                 f"{kind.name} round", f"moxi rounds rule {name} {item} --record PTR")


def unblocked(kind: Kind, ref: str | None, *, name: str, state: states.State,
              settings, stage: str | None = None) -> list[Unmet]:
    """For a kind that `names_unblocked`: refuses a `ref` not given or not of the forms,
    a round, stage or question that isn't there, a build that landed or was dropped, a
    question ruled, withdrawn or moved away, and the build's own `stage`. With
    `unblocks_level` too, it refuses a named build below that level, a named stage with
    no build, and a question that holds no build at that level or higher. For a kind
    that names nothing, a `ref` given is refused. `state` is the round `name`'s own."""
    if not kind.names_unblocked:
        if ref is None:
            return []
        return [Unmet(f"kind {kind.name} names nothing it unblocks, and --unblocks is "
                      "given", "leave --unblocks out, or give a kind that names what it "
                      "unblocks")]
    fix = f"--unblocks {_UNBLOCKS_FORMS}"
    if ref is None or not str(ref).strip():
        return [Unmet(f"kind {kind.name} names what it unblocks", fix)]
    found = _UNBLOCKS.fullmatch(str(ref).strip())
    if found is None:
        return [Unmet(f"{ref!r} names nothing kind {kind.name} can unblock", fix)]
    where = found["holder"] or name
    if where != name:
        state, unreadable = _other(where, settings)
        if unreadable is not None:
            return [unreadable]
    item = found["item"]
    if where == name and item == stage:
        return [Unmet(f"{stage} can't unblock itself", fix)]
    configured_levels = levels.configured(settings)
    floor = next((one for one in configured_levels if one.name == kind.unblocks_level),
                 None)
    if found["letter"] == "B":
        return _stage_unblocked(kind, item, where, state, configured_levels, floor)
    return _question_unblocked(kind, item, where, state, configured_levels, floor)


def change(stage: str | None, *, state: states.State | None, reason: str | None,
           by: str | None) -> list[Unmet]:
    """For a change of a build's kind, level or rank: refuses one with no reason, and
    one by the builder its stage's open build was commissioned to."""
    unmet = []
    if reason is None or not str(reason).strip():
        unmet.append(Unmet("a change of kind, level or rank needs --reason TEXT",
                           "say why with --reason TEXT"))
    builder = None if stage is None or state is None else _builder(state, stage)
    if builder is not None and by == builder:
        unmet.append(Unmet(f"{stage}'s builder can't change its level; a lead or the "
                           "operator does", "run it as a lead or the operator (--as NAME)"))
    return unmet


def rank(value) -> Unmet | None:
    """Refuses a rank that is not a whole number from `settings.RANK_MIN` to
    `settings.RANK_MAX`; a whole number written as text is one."""
    number = value
    if isinstance(value, str):
        try:
            number = int(value.strip())
        except ValueError:
            number = None
    if (not isinstance(number, bool) and isinstance(number, int)
            and own.RANK_MIN <= number <= own.RANK_MAX):
        return None
    return Unmet(f"rank must be a whole number from {own.RANK_MIN} to {own.RANK_MAX}",
                 f"give --rank N, N from {own.RANK_MIN} to {own.RANK_MAX}")


def refusals(kind_name: str, *, name: str, state: states.State, stage: str | None = None,
             unblocks: str | None = None, rank_value=None, is_change: bool = False,
             reason: str | None = None, by: str | None = None, settings=None,
             env=None) -> list[Unmet]:
    """Every guard of the kind `kind_name` that doesn't hold for the round `name`, whose
    state is `state`, and the stage `stage` of it. With no stage (a kind given to the
    round as a whole), the guards that read a stage, `needs_target_red` and
    `names_unblocked`, are not run. `rank_value` is checked when given; `is_change`
    runs the guards of a change, with `reason` and `by`. An unknown kind is the only
    refusal given for it."""
    settings = own.load() if settings is None else settings
    kinds = configured(settings)
    missing = unknown(kind_name, kinds)
    if missing is not None:
        return [missing]
    kind = kinds[kind_name]
    unmet: list[Unmet] = []
    if stage is not None:
        repo = _repo(state, stage)
        found = target_red(kind, repo, settings=settings, env=env)
        if found is not None:
            unmet.append(found)
        unmet += unblocked(kind, unblocks, name=name, state=state, settings=settings,
                           stage=stage)
    found = ruled(kind, name=name, state=state)
    if found is not None:
        unmet.append(found)
    if rank_value is not None:
        found = rank(rank_value)
        if found is not None:
            unmet.append(found)
    if is_change:
        unmet += change(stage, state=state, reason=reason, by=by)
    return unmet


def run(kind_name: str, *, name: str, state: states.State, stage: str | None = None,
        unblocks: str | None = None, rank_value=None, is_change: bool = False,
        reason: str | None = None, by: str | None = None, settings=None,
        env=None) -> Kind:
    """The kind `kind_name`, once every guard `refusals` runs holds; raises `Refused`
    with all that don't."""
    settings = own.load() if settings is None else settings
    unmet = refusals(kind_name, name=name, state=state, stage=stage, unblocks=unblocks,
                     rank_value=rank_value, is_change=is_change, reason=reason, by=by,
                     settings=settings, env=env)
    if unmet:
        raise Refused(unmet)
    return configured(settings)[kind_name]


def _repo(state: states.State, stage: str) -> str | None:
    """The repo the stage is built in, as the plan declares it; None for a stage the
    plan doesn't hold or one that is a round of its own."""
    return next((one.repo for one in state.stages if one.id == stage), None)


def _builder(state: states.State, stage: str) -> str | None:
    """The builder the stage's open build was commissioned to, or None."""
    build = levels.open_build(state, stage)
    if build is None:
        return None
    return next((event.get("builder") for event in state.history
                 if event.get("n") == build.n), None)


def _other(where: str, settings) -> tuple[states.State | None, Unmet | None]:
    """The state of the round `where`, or why it can't be read."""
    from . import showing

    try:
        shown = showing.show(where, settings=settings, refresh=False)
    except RoundsError as exc:
        return None, Unmet(f"{where} can't be found to unblock: {exc.reason}",
                           f"--unblocks {_UNBLOCKS_FORMS}")
    if shown.unreadable is not None:
        return None, Unmet(f"{where} can't be read: {shown.unreadable.reason}",
                           f"moxi rounds show {where}")
    return shown.state, None


def _order(state: states.State, stage: str,
           configured_levels: tuple[levels.Level, ...]) -> float:
    """Where the stage's open build stands: its level's order, the plain level's for a
    build with no level on record."""
    placed = levels.stage_level(state, stage, configured_levels)
    return levels.plain(configured_levels).order if placed is None else placed["order"]


def _stage_unblocked(kind: Kind, stage: str, where: str, state: states.State,
                     configured_levels: tuple[levels.Level, ...],
                     floor: levels.Level | None) -> list[Unmet]:
    shown = f"moxi rounds show {where}"
    if not any(one.id == stage for one in state.stages):
        return [Unmet(f"{where} has no stage {stage} to unblock", shown)]
    build = builds.current(state, stage)
    if build is not None and levels.open_build(state, stage) is None:
        return [Unmet(f"{where} {stage}'s build has ended, so there is nothing to unblock",
                      f"--unblocks {_UNBLOCKS_FORMS}, naming open work")]
    if floor is None:
        return []
    if build is None:
        return [Unmet(f"kind {kind.name} needs what it unblocks at {floor.name} or higher, "
                      f"and {where} {stage} has no build", shown)]
    order = _order(state, stage, configured_levels)
    if order > floor.order:
        return [Unmet(f"kind {kind.name} needs what it unblocks at {floor.name} or higher, "
                      f"and {where} {stage} stands at "
                      f"{_level_name(state, stage, configured_levels)}",
                      "give another kind")]
    return []


def _question_unblocked(kind: Kind, question_id: str, where: str, state: states.State,
                        configured_levels: tuple[levels.Level, ...],
                        floor: levels.Level | None) -> list[Unmet]:
    shown = f"moxi rounds show {where}"
    question = next((one for one in state.questions if one.id == question_id), None)
    if question is None:
        return [Unmet(f"{where} has no question {question_id} to unblock", shown)]
    now = questions.current(question, state)
    if now in (questions.RULED, questions.WITHDRAWN, questions.MOVED):
        return [Unmet(f"{where} {question_id} is {now}, so there is nothing to unblock",
                      f"--unblocks {_UNBLOCKS_FORMS}, naming open work")]
    if floor is None:
        return []
    held = question.blocks
    stages = ([one.id for one in state.stages] if held == "all"
              else [] if held in (None, "none") else list(held))
    if any(levels.open_build(state, stage) is not None
           and _order(state, stage, configured_levels) <= floor.order for stage in stages):
        return []
    return [Unmet(f"kind {kind.name} needs what it unblocks at {floor.name} or higher, and "
                  f"{where} {question_id} holds no build at that level", "give another kind")]


def _level_name(state: states.State, stage: str,
                configured_levels: tuple[levels.Level, ...]) -> str:
    placed = levels.stage_level(state, stage, configured_levels)
    return levels.plain(configured_levels).name if placed is None else placed["level"]


__all__ = ["RULING_PREFIX", "Kind", "change", "configured", "listed", "rank",
           "red_target_fix", "refusals", "ruled", "run", "target_red", "unblocked",
           "unknown"]
