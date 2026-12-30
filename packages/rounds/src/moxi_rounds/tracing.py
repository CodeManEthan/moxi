"""Tracing: the rulings a design follows, and the check that it follows them all.

A design's block has one trace row for each ruling the design follows and each
commitment it makes. A row cites a standing ruling of the project (`S<n>`), a ruling of
the round (`C<n>`), a ruling of another round of the project (`<project>/<slug>:C<n>`)
or a commitment (`R<n>`), and says what became of it: `carried`, `amended` or `cut`.

**Another round's ruling** is read in its own round's log, which a `Rounds` reader
(`rounds_of`) reads once for a check or a listing, and its replacements are followed in
that log: one that replaced it is named and given under its full id
(`<project>/<slug>:C9`). Its own stages, which name that round's builds, are never read:
the row's `stages` say which stages of this round it applies to, every stage when it
names none. It is never in the trace set. Where no reader is given, such a row cites
nothing that is found.

**The trace set** of a round is what its design owes a row: the round's rulings that say
what is built and that stand, and the standing rulings the round was opened with, each
as it stands now. A ruling the round was opened with that was replaced since is in the
set as the ruling that stands in its place, and a row that cites the replaced id is
stale. A ruling that only changed a record (a skip, a parking and the like) is never
in it, and neither is one that was taken back.

**The check** is run over a version's rows when the version is frozen, where the
round's project asks for it. It is arithmetic over ids, and a version passes when:

- every ruling of the trace set has a row;
- every commitment of the block has a row;
- every `amended` or `cut` row has a pointer to where the operator said so, or names a
  question of the round that is open;
- every `carried` row says where in the design it is carried;
- no row cites a ruling that was replaced or taken back. Such a row is stale, and is
  listed with the ruling that stands in its place, when one does;
- where the round's opening holds it to the ruling search (`State.ruling_search`), the
  block declares at least one `[[search]]`, one of them gives words (`searching.has_words`),
  and every hit of the searches as the freezing ran them, other than the round's own
  rulings, is cited by a row or listed in a search's `passed`. A `passed` id that no
  search found is noted, and fails nothing.

`check` gives the `Result`; the freezing records it in its event, and `recorded` reads
it back. A version frozen where the check was not asked for records that. The setting
is read when a version is frozen and at no other time: the result of a version stands
as recorded, and turning the check on or off reaches a round at its next freezing.

**What waits on it.** `outcome` says what a version's recorded check comes to: it
passes, it fails, or it did not run, which is what a version whose event holds no
result reads as. The design is verified only while its current version passes
(`steps`), the questions step waits on the same, and a design report is refused on a
version that did not run the check, as a publishable one is on a version that fails
it (`verdicts`). A version frozen where the check was not asked for passes.

**After a freezing.** A ruling that says what is built and has no row in the current
version holds up the stages it applies to, and no other stage, until a version cites
it: `holding` gives the rulings that hold up one stage. A ruling that replaces another
is such a ruling. A row gone stale holds up nothing by itself; `stale` lists the rows
as they read now.

**What a build is given.** `given` lists the rulings a build of one stage follows, each
as it stands now, and `follows` says whether one ruling is among them, standing or not;
the commission block prints the first, and what `next` tells an open build of later
rulings reads the second, so the two never disagree. In a round whose flow has a
design step they are the rulings the current version cites for the stage: a cited
ruling that was replaced is given as the ruling that stands in its place, and one that
was taken back is not given. In a round with no design step, or one the operator
skipped, there are no rows to read, so they are the round's own rulings that say what
is built and name every stage or this one; the project's standing rulings reach such a
build only as the lead's scope warning.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import (corrections, design_block, flows, folders, log, pointers, questions,
               ruling, searching, skips, versions)
from . import state as states
from .errors import NoLog, Unmet, Unreadable

if TYPE_CHECKING:
    from . import answering

_STANDING = "S"
_ROUND = "C"
_EVERY = ruling.EVERY_STAGE
_DESIGN = "design"

#: What `Result.unsearched` holds where the block declares no search, and where none of
#: its searches gives words.
NO_SEARCH = "no search"
NO_WORDS = "no search by words"
_UNSEARCHED = {NO_SEARCH: "no ruling search declared",
               NO_WORDS: "no ruling search by words declared"}

#: Reads another round of the project by its name, `<project>/<slug>`: the state of its
#: log, or None where the project has no such round or its log can't be read. A reader made
#: with `cited` gives what a citation reads of that round alone (`answering.Cited`), which
#: is all this module takes of it.
Rounds = Callable[[str], "states.State | answering.Cited | None"]


def rounds_of(project: str, rounds_dir: Path, *, cited: bool = False) -> Rounds:
    """A `Rounds` reader of the rounds of `project`, whose rounds folder is
    `rounds_dir`: each round's log is read and folded the first time it is asked for,
    and kept; inside `needs.reading()` the fold is the block's while the log is
    unchanged (`needs.round_state`). With `cited` what a citation reads of the round is
    given and not its state (`needs.cited`), for a walk of many rounds that lets go of
    their folds. A name of another project reads as None."""
    read: dict[str, states.State | answering.Cited | None] = {}

    def round_state(name: str) -> states.State | answering.Cited | None:
        if name not in read:
            read[name] = _round_state(project, Path(rounds_dir), name, cited=cited)
        return read[name]

    return round_state


def _round_state(project: str, rounds_dir: Path, name: str, *,
                 cited: bool) -> states.State | answering.Cited | None:
    owner, _slash, slug = name.partition("/")
    if owner != project or not folders.is_slug(slug):
        return None
    # The needs module reads through the write path, which reaches this one: it is
    # loaded when another round is first read.
    from . import needs
    path = log.round_log(rounds_dir / slug)
    try:
        return needs.cited(path) if cited else needs.round_state(path)
    except (NoLog, Unreadable):
        return None


def other(ruling_id: object) -> tuple[str, str] | None:
    """The round's name and the ruling's id in that round's log, where `ruling_id`
    cites a ruling of another round, `<project>/<slug>:C<n>`; None for any other id."""
    found = (design_block.OTHER_RULING.fullmatch(ruling_id)
             if isinstance(ruling_id, str) else None)
    return None if found is None else (found["name"], found["id"])


def _as_cited(one: states.Ruling, name: str) -> states.Ruling:
    """A ruling of the round `name` with every id it holds of that round's log written
    in full, as a row of another round cites it."""

    def full(ruling_id: str | None) -> str | None:
        return None if ruling_id is None else f"{name}:{ruling_id}"

    return replace(one, id=full(one.id), supersedes=full(one.supersedes),
                   revokes=full(one.revokes), replaced_by=full(one.replaced_by),
                   revoked_by=full(one.revoked_by))


@dataclass(frozen=True)
class Stale:
    """A row that cites a ruling which no longer stands: the `id` the row cites, the
    ruling that stands in its place (`replaced_by`, None when none does) and the
    ruling that took it, or the last of what replaced it, back (`revoked_by`)."""

    id: str
    replaced_by: str | None = None
    revoked_by: str | None = None


@dataclass(frozen=True)
class Result:
    """What the check found of one version.

    - `asked`: whether the check was asked for when the version was frozen. Where it
      was not, nothing else is filled in.
    - `missing`: the rulings of the trace set that have no row.
    - `commitments`: the commitments that have no row.
    - `unrecorded`: the `amended` and `cut` rows with neither a pointer nor an open
      question.
    - `unplaced`: the `carried` rows that do not say where.
    - `stale`: the rows that cite a ruling which was replaced or taken back.
    - `unsearched`: `NO_SEARCH` where the round is held to the ruling search and the
      block declares none, `NO_WORDS` where none of its searches gives words, else
      None.
    - `unread`: the hits of the searches, other than the round's own rulings, that no
      row cites and no `passed` lists.
    - `unfound`: the ids a `passed` lists that no search found, a note that fails
      nothing.
    """

    asked: bool = True
    missing: tuple[str, ...] = ()
    commitments: tuple[str, ...] = ()
    unrecorded: tuple[str, ...] = ()
    unplaced: tuple[str, ...] = ()
    stale: tuple[Stale, ...] = ()
    unsearched: str | None = None
    unread: tuple[str, ...] = ()
    unfound: tuple[str, ...] = ()

    @property
    def passes(self) -> bool:
        """Whether the version passes: true also where the check was not asked for,
        since nothing then waits on it."""
        return not (self.missing or self.commitments or self.unrecorded
                    or self.unplaced or self.stale or self.unsearched or self.unread)

    def stored(self) -> dict:
        """The result as a freezing's event holds it."""
        if not self.asked:
            return {"asked": False}
        return {"asked": True, "passes": self.passes, "missing": list(self.missing),
                "commitments": list(self.commitments),
                "unrecorded": list(self.unrecorded), "unplaced": list(self.unplaced),
                "stale": [stale_data(one) for one in self.stale],
                "unsearched": self.unsearched, "unread": list(self.unread),
                "unfound": list(self.unfound)}


NOT_ASKED = Result(asked=False)


def stale_data(one: Stale) -> dict:
    """A stale row as data."""
    return {"id": one.id, "replaced_by": one.replaced_by, "revoked_by": one.revoked_by}


def recorded(version: states.Version | None) -> Result | None:
    """The result recorded for `version` when it was frozen. None for no version, and
    for one whose event holds no result: it was frozen before any check was known. A
    result recorded before the ruling search was checked reads as having found
    nothing of it."""
    found = None if version is None else version.trace
    if not isinstance(found, dict) or not isinstance(found.get("asked"), bool):
        return None
    if not found["asked"]:
        return NOT_ASKED

    def ids(key: str) -> tuple[str, ...]:
        return tuple(one for one in found.get(key) or () if isinstance(one, str))

    unsearched = found.get("unsearched")
    return Result(
        missing=ids("missing"), commitments=ids("commitments"),
        unrecorded=ids("unrecorded"), unplaced=ids("unplaced"),
        stale=tuple(Stale(one["id"], one.get("replaced_by"), one.get("revoked_by"))
                    for one in found.get("stale") or ()
                    if isinstance(one, dict) and isinstance(one.get("id"), str)),
        unsearched=unsearched if unsearched in _UNSEARCHED else None,
        unread=ids("unread"), unfound=ids("unfound"))


# -- the set and the rows ----------------------------------------------------------------

def trace_set(state: states.State, register: states.State | None) -> tuple[str, ...]:
    """The ids the round's design owes a row: the standing rulings the round was
    opened with, each as it stands now, then the round's rulings that say what is
    built and stand. A ruling the round was opened with that was replaced since is
    owed as the ruling that stands at the end of what replaced it, and one that was
    taken back, or whose replacement was, is owed nothing. `register` is the state of
    the project's log; with None, what stands of the project's rulings is not known
    and each one the round was opened with is owed."""
    inherited = [one if register is None else _stands_as(register, one)
                 for one in state.inherits]
    inherited = [one for one in inherited if one is not None]
    own = [one.id for one in corrections.live(state.rulings)
           if one.kind == ruling.SUBSTANCE and one.id is not None]
    return tuple(dict.fromkeys([*inherited, *own]))


def rows(state: states.State, declared: Mapping | None = None) -> tuple[dict, ...]:
    """The trace rows of `declared`, what a version's block declared; the current
    version's when left out. Each is as the freezing's event holds it."""
    if declared is None:
        declared = versions.declarations(state)
    return tuple(one for one in declared.get("trace") or ()
                 if isinstance(one, dict) and isinstance(one.get("id"), str))


def check(state: states.State, register: states.State | None,
          declared: Mapping | None = None, *, asked: Iterable[str] = (),
          on_closed: Callable[[str], bool] | None = None, others: Rounds | None = None,
          searches: Iterable[Mapping] | None = None, name: str | None = None) -> Result:
    """Check the rows of `declared` against the round as `state` gives it.

    - `register`: the state of the project's log, which says what stands of the
      project's rulings.
    - `declared`: what a version's block declared; the current version's when left
      out.
    - `asked`: the ids of questions to count as open beside the ones on record, for a
      block whose own questions the record does not hold yet.
    - `on_closed`: answers whether a round, by name, is closed, for a question parked
      until another round closes; `questions.is_closed` when left out.
    - `others`: reads the other rounds a row cites; with None such a row is checked
      for nothing but its keys.
    - `searches`: the block's ruling searches as the freezing ran them, each with its
      `words`, `tags`, `passed` and `hits` (ids), where the round is held to the
      search; None where it is not, and nothing of the search is checked.
    - `name`: the round's name, whose own rulings a search's hits leave out.
    """
    if declared is None:
        declared = versions.declarations(state)
    listed = rows(state, declared)
    cited = {one["id"] for one in listed}
    open_now = set(asked) | {
        one.id for one in state.questions
        if questions.current(one, state, on_closed=on_closed) == questions.OPEN}
    committed = [one.get("id") for one in declared.get("commitment") or ()
                 if isinstance(one, dict)]
    return Result(
        missing=tuple(one for one in trace_set(state, register) if one not in cited),
        commitments=tuple(one for one in committed if one not in cited),
        unrecorded=tuple(
            one["id"] for one in listed
            if one.get("as") in (design_block.AMENDED, design_block.CUT)
            and pointers.shape(one.get("record")) is None
            and one.get("question") not in open_now),
        unplaced=tuple(one["id"] for one in listed
                       if one.get("as") == design_block.CARRIED
                       and not (one.get("where") or "").strip()),
        stale=stale(state, register, declared, others=others),
        **_searched(searches, cited, name))


def _searched(searches: Iterable[Mapping] | None, cited: set[str],
              name: str | None) -> dict:
    """What the check finds of the ruling searches, as `Result`'s `unsearched`,
    `unread` and `unfound`; nothing for None, a round not held to the search."""
    if searches is None:
        return {}
    searches = [one for one in searches if isinstance(one, Mapping)]
    unsearched = None
    if not searches:
        unsearched = NO_SEARCH
    elif not any(searching.has_words(one.get("words")) for one in searches):
        unsearched = NO_WORDS
    hits = list(dict.fromkeys(hit for one in searches for hit in one.get("hits") or ()))
    passed = list(dict.fromkeys(hit for one in searches for hit in one.get("passed") or ()))
    own = None if name is None else f"{name}:"
    return {"unsearched": unsearched,
            "unread": tuple(hit for hit in hits
                            if not (own is not None and hit.startswith(own))
                            and hit not in cited and hit not in passed),
            "unfound": tuple(hit for hit in passed if hit not in hits)}


def stale(state: states.State, register: states.State | None,
          declared: Mapping | None = None, *,
          others: Rounds | None = None) -> tuple[Stale, ...]:
    """The rows of `declared` (the current version's when left out) that cite a ruling
    which was replaced or taken back, as the logs read now. A row of another round's
    ruling is read in that round's log, through `others`."""
    found = []
    for one in rows(state, declared):
        cited = _find(state, register, one["id"], others)
        if cited is None or corrections.stands(cited):
            continue
        last = _last(state, register, cited, others)
        found.append(Stale(
            id=one["id"],
            replaced_by=last.id if corrections.stands(last) else None,
            revoked_by=last.revoked_by))
    return tuple(found)


def _log_of(state: states.State, register: states.State | None, ruling_id: str,
            others: Rounds | None = None) -> states.State | None:
    """The log that holds a ruling of that id: the other round's for one of another
    round, read through `others`; the project's for a standing ruling; the round's for
    one of its own; None for a commitment, and for another round's where `others` is
    None or finds no such round."""
    named = other(ruling_id)
    if named is not None:
        return None if others is None else others(named[0])
    if ruling_id.startswith(_STANDING):
        return register
    return state if ruling_id.startswith(_ROUND) else None


def _find(state: states.State, register: states.State | None, ruling_id: str,
          others: Rounds | None = None) -> states.Ruling | None:
    held = _log_of(state, register, ruling_id, others)
    if held is None:
        return None
    named = other(ruling_id)
    if named is None:
        return corrections.find(held, ruling_id)
    found = corrections.find(held, named[1])
    return None if found is None else _as_cited(found, named[0])


def find(state: states.State, register: states.State | None, ruling_id: str, *,
         others: Rounds | None = None) -> states.Ruling | None:
    """The ruling a row's id `ruling_id` cites, in the log that holds it; one of another
    round with every id it holds written in full. None when none is found."""
    return _find(state, register, ruling_id, others)


def other_rulings(state: states.State,
                  others: Rounds | None) -> tuple[tuple[states.Ruling, states.State], ...]:
    """Every ruling of each other round a row of the current version cites, with every
    id it holds written in full, each with the state of its round's log, oldest first
    within a round. Empty with no `others`."""
    if others is None:
        return ()
    names = dict.fromkeys(named[0] for one in rows(state)
                          if (named := other(one["id"])) is not None)
    found = []
    for name in names:
        held = others(name)
        if held is not None:
            found += [(_as_cited(one, name), held) for one in held.rulings
                      if one.id is not None]
    return tuple(found)


def _last(state: states.State, register: states.State | None, cited: states.Ruling,
          others: Rounds | None = None) -> states.Ruling:
    """The ruling at the end of what replaced `cited`: the one that stands in its
    place, or the one that was taken back."""
    seen = {cited.id}
    while cited.replaced_by is not None and cited.replaced_by not in seen:
        later = _find(state, register, cited.replaced_by, others)
        if later is None:
            break
        seen.add(later.id)
        cited = later
    return cited


def _stands_as(register: states.State, ruling_id: str) -> str | None:
    """The id a standing ruling stands as now: its own, the id of the ruling that
    stands in its place, or None when nothing of it stands."""
    found = corrections.find(register, ruling_id)
    if found is None:
        return None
    last = _last(register, register, found)
    return last.id if corrections.stands(last) else None


# -- what a version's check holds up -----------------------------------------------------

#: What the check recorded for a version comes to (`outcome`).
PASSES = "passes"
FAILS = "fails"
NOT_RUN = "not run"


def outcome(version: states.Version | None) -> str:
    """What the check recorded for `version` comes to: `PASSES` where it passed, and
    where it was not asked for, as nothing waits on a check that was not asked for;
    `FAILS` where it found what fails it; `NOT_RUN` for no version, and for a version
    whose event holds no result it can read, as no check is known to have run on it."""
    found = recorded(version)
    if found is None:
        return NOT_RUN
    return PASSES if found.passes else FAILS


def said(version: states.Version) -> str:
    """What the check recorded for `version`, in one line: `trace: v3 passes`, the
    ids of what fails it, or that the version holds no result."""
    found = recorded(version)
    if found is None:
        return f"trace: v{version.n} holds no result: the check did not run on it"
    if not found.asked:
        return f"trace: v{version.n} was frozen where the check was not asked for"
    return lines({**found.stored(), "version": version.n, "stale_now": ()})[0]


def unmet(version: states.Version, *, fold: str) -> Unmet | None:
    """What waits on the check of `version`, as a step's wait or a verb's refusal
    names it; None where it passes. `fold` is the command that freezes a version."""
    found = outcome(version)
    if found == PASSES:
        return None
    if found == NOT_RUN:
        return Unmet(f"{said(version)}; a version the check ran on and passes is "
                     "waited for", f"freeze the design again: {fold}")
    return Unmet(f"{said(version)}; a version whose rows pass is waited for",
                 f"give {versions.DESIGN_FILE} the rows, then {fold}")


def passes(state: states.State) -> bool:
    """Whether the current version passes the trace check, as recorded when it was
    frozen (`outcome`). A version whose check was not asked for passes; a design never
    frozen does not, and neither does a version whose event holds no result."""
    return outcome(versions.current(state)) == PASSES


def is_asked(state: states.State) -> bool:
    """Whether the check was asked for when the current version was frozen."""
    found = recorded(versions.current(state))
    return found is not None and found.asked


def applies_to(one: states.Ruling, stage: str) -> bool:
    """Whether a round's ruling applies to `stage`: it names every stage, or names
    that one."""
    if one.stages == _EVERY:
        return True
    return not isinstance(one.stages, str) and stage in (one.stages or ())


def unrowed(state: states.State, stage: str) -> tuple[states.Ruling, ...]:
    """The round's rulings that say what is built, stand, apply to `stage` and have no
    row in the current version, oldest first. None for a design never frozen."""
    if versions.current(state) is None:
        return ()
    cited = {one["id"] for one in rows(state)}
    return tuple(one for one in corrections.live(state.rulings)
                 if one.kind == ruling.SUBSTANCE and one.id not in cited
                 and applies_to(one, stage))


def holding(state: states.State, stage: str,
            register: states.State | None = None) -> tuple[states.Ruling, ...]:
    """The rulings that hold up the stage `stage` until a version of the design cites
    them, where the check was asked for when the current version was frozen, and
    nothing where it was not: each id of the trace set as it stands now that has no
    row in the current version and applies to the stage. A round's ruling applies
    when it names every stage or this one; a standing ruling when it has no scope or
    its scope names the repo the stage builds in. So a ruling recorded after the
    freezing holds, and so does one that replaced a ruling the round was opened with.
    A ruling that only changed a record is never one, and a row gone stale holds up
    nothing by itself.

    `register` is the state of the project's log; with None, only the round's own
    rulings are read."""
    if not is_asked(state):
        return ()
    cited = {one["id"] for one in rows(state)}
    found = []
    for ruling_id in trace_set(state, register):
        if ruling_id in cited:
            continue
        one = _find(state, register, ruling_id)
        if one is None:
            continue
        if ruling_id.startswith(_STANDING):
            if scope_reaches(one, state, stage):
                found.append(one)
        elif applies_to(one, stage):
            found.append(one)
    return tuple(found)


def scope_reaches(one: states.Ruling, state: states.State, stage: str) -> bool:
    """Whether the repos of the scope of `one`, a standing ruling, name the repo the
    stage builds in: always, for a ruling with no scope."""
    if not one.scope:
        return True
    repo = next((had.repo for had in state.stages if had.id == stage), None)
    return repo is not None and any(part.get("repo") == repo for part in one.scope)


# -- what is shown ------------------------------------------------------------------------

def shown(state: states.State, register: states.State | None, *,
          others: Rounds | None = None) -> dict | None:
    """The current version's check as data, for a listing: its `version`, the result
    as recorded when it was frozen (`asked`, None where the event holds no result,
    and with it `passes` and each list of ids), and `stale_now`, the rows that cite a
    ruling which no longer stands as the logs read now: the ones the freezing found
    and the ones corrected since, another round's read through `others`. None for a
    design never frozen."""
    version = versions.current(state)
    if version is None:
        return None
    found = recorded(version)
    now = {one.id: one for one in (() if found is None else found.stale)}
    now.update((one.id, one) for one in stale(state, register, others=others))
    result = ({"asked": None} if found is None else
              {**Result().stored(), **found.stored()})
    return {"version": version.n, **result,
            "stale_now": [stale_data(one) for one in now.values()]}


def lines(found: Mapping | None) -> list[str]:
    """What `shown` gave, in lines: the result where the check was asked for, with
    the ids of what fails it and a note of the `passed` ids no search found, then each
    row that is stale now."""
    if found is None:
        return []
    said = []
    if found["asked"]:
        fails = [f"{what} {', '.join(found[key])}" for key, what in (
            ("missing", "no row for"),
            ("commitments", "no row for the commitment"),
            ("unrecorded", "amended or cut with no pointer and no open question:"),
            ("unplaced", "carried with no where:")) if found[key]]
        if found["stale"]:
            fails.append("stale: " + ", ".join(one["id"] for one in found["stale"]))
        if found.get("unsearched") in _UNSEARCHED:
            fails.append(_UNSEARCHED[found["unsearched"]])
        if found.get("unread"):
            fails.append("found by a search and not read: " + ", ".join(found["unread"]))
        said.append(f"trace: v{found['version']} "
                    + ("passes" if found["passes"] else f"fails: {'; '.join(fails)}"))
        if found.get("unfound"):
            said.append(f"note: passed lists {', '.join(found['unfound'])}, which no "
                        "search found")
    said += [f"stale row: {stale_line(one)}" for one in found["stale_now"]]
    return said


def stale_line(one: Mapping) -> str:
    """A stale row in words: `C7, replaced by C12`."""
    if one["replaced_by"] is not None:
        return f"{one['id']}, replaced by {one['replaced_by']}"
    return f"{one['id']}, taken back by {one['revoked_by']}"


# -- what a build is given ---------------------------------------------------------------

@dataclass(frozen=True)
class Given:
    """One ruling a build is given: the `ruling` as it stands now, `replaces`, the id
    the design's row cites when that ruling was replaced by this one, else None, and
    `held`, the state of the log that holds it, None where it was not read."""

    ruling: states.Ruling
    replaces: str | None = None
    held: states.State | None = field(default=None, compare=False, repr=False)


def designed(state: states.State) -> bool:
    """Whether the rulings a build follows are read from a design's rows: whether the
    round's flow has a design step the operator did not skip."""
    return flows.has(state.steps, _DESIGN) and not skips.is_skipped(state, _DESIGN)


def _cited(state: states.State, register: states.State | None, stage: str,
           others: Rounds | None = None) -> Iterator[states.Ruling]:
    """The rulings that say what is built and that a `carried` or `amended` row of the
    current version cites for `stage`, naming no stage or this one, in row order."""
    for one in rows(state):
        if one.get("as") not in (design_block.CARRIED, design_block.AMENDED):
            continue
        named = one.get("stages") or ()
        if named and stage not in named:
            continue
        cited = _find(state, register, one["id"], others)
        if cited is not None and cited.kind == ruling.SUBSTANCE:
            yield cited


def given(state: states.State, register: states.State | None, stage: str, *,
          others: Rounds | None = None) -> tuple[Given, ...]:
    """The rulings a build of `stage` follows, each as it stands now.

    With a design step: in the order the current version's rows cite them, each
    standing ruling and ruling of the round with a `carried` or `amended` row that
    names no stage or names this one. A cited ruling that was replaced is given as the
    ruling that stands in its place, with the id the row cites, and only when that
    ruling's own scope does not leave the stage out: a round's ruling names every
    stage or this one, a standing ruling names no repo or the repo the stage builds
    in. A cited ruling that was taken back is not given, and neither is one whose
    replacement was. A cited ruling of another round, read through `others`, is given
    as the ruling that stands at the end of its chain in that round's log, whatever
    that round's stages: the row's `stages` alone say where it applies.

    With no design step, or a skipped one: the round's rulings that say what is built, stand, and
    name every stage or this one, oldest first. No standing ruling is given.
    """
    if not designed(state):
        return tuple(Given(one) for one in corrections.live(state.rulings)
                     if one.kind == ruling.SUBSTANCE and applies_to(one, stage))
    found: list[Given] = []
    seen: set[str] = set()
    for cited in _cited(state, register, stage, others):
        last = _last(state, register, cited, others)
        if not corrections.stands(last) or last.id in seen:
            continue
        if (last is not cited and other(cited.id) is None
                and not _reaches(last, state, stage)):
            continue
        seen.add(last.id)
        found.append(Given(last, replaces=None if last is cited else cited.id,
                           held=_log_of(state, register, last.id, others)))
    return tuple(found)


def follows(state: states.State, register: states.State | None,
            one: states.Ruling, stage: str, *, others: Rounds | None = None) -> bool:
    """Whether `one` is among the rulings a build of `stage` follows as `given` reads
    them, whether or not it stands now: with a design step, a ruling a row cites
    for the stage, or one that replaced it, directly or through others, and whose own
    scope reaches the stage (a ruling of another round, named by its full id and read
    through `others`, reaches every stage its row names); with none, a ruling of the
    round that says what is built and names every stage or this one."""
    if one.id is None or one.kind != ruling.SUBSTANCE:
        return False
    if not designed(state):
        return one.id.startswith(_ROUND) and applies_to(one, stage)
    for cited in _cited(state, register, stage, others):
        if cited.id == one.id:
            return True
        if _replaced_into(state, register, cited, one.id, others):
            return other(cited.id) is not None or _reaches(one, state, stage)
    return False


def _replaced_into(state: states.State, register: states.State | None,
                   cited: states.Ruling, ruling_id: str,
                   others: Rounds | None = None) -> bool:
    """Whether the ruling `ruling_id` replaced `cited`, directly or through others."""
    seen = {cited.id}
    while cited.replaced_by is not None and cited.replaced_by not in seen:
        if cited.replaced_by == ruling_id:
            return True
        later = _find(state, register, cited.replaced_by, others)
        if later is None:
            return False
        seen.add(later.id)
        cited = later
    return False


def _reaches(one: states.Ruling, state: states.State, stage: str) -> bool:
    """Whether the scope of `one`, a ruling that replaced a cited one, names `stage`."""
    if one.stages is not None:
        return applies_to(one, stage)
    return scope_reaches(one, state, stage)


__all__ = [
    # keep-sorted start
    "FAILS",
    "Given",
    "NOT_ASKED",
    "NOT_RUN",
    "NO_SEARCH",
    "NO_WORDS",
    "PASSES",
    "Result",
    "Rounds",
    "Stale",
    "applies_to",
    "check",
    "designed",
    "find",
    "follows",
    "given",
    "holding",
    "is_asked",
    "lines",
    "other",
    "other_rulings",
    "outcome",
    "passes",
    "recorded",
    "rounds_of",
    "rows",
    "said",
    "scope_reaches",
    "shown",
    "stale",
    "stale_data",
    "stale_line",
    "trace_set",
    "unmet",
    "unrowed",
    # keep-sorted end
]
