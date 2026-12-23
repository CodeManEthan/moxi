"""The ruling search: the rulings of one project that match words or tags, across its
register and every round, open, closed and dropped.

**What it finds.** Rulings of substance only: an act on the process is no ruling a
design follows. By default only rulings that stand. A ruling that matches but was
replaced is found as the ruling that stands at the end of what replaced it, matched or
not, and once however many of its chain match; one that was taken back, or whose chain
ends in one taken back, is left out. With `every` a replaced or taken back ruling that
matches is found too, as itself, with what replaced or took it back.

**What matches** (`Query`). Each query word, cut and folded by the core's word cutter
(`moxi.words`), matches a word of the ruling that starts with it, so `tag` finds `tags`
and `tagged`; the words of a ruling are those of its sentence, its tags and the sentence
of the question it answers, not the operator's words kept with it. A ruling matches the
words when every query word matches. Query tags match a ruling carrying any of them.
`untagged` finds every ruling that stands and carries no tag. A ruling found by any of
the three is found: the search is for recall. A ruling found through one it replaced is
matched by that ruling's own words and tags, each ruling on its own.

**The hits** (`Hit`) are in log order: the register's (`S<n>`) first, then each round's
(`<project>/<slug>:C<n>`) by when the round opened, the round's name after that, and
within a log in the order its rulings were recorded. Nothing is ranked, nothing tops up
a short list, and the same logs give the same hits.

**Three ways in.**

- `search(project, query, ...)`, the verb's: it brings the index up to the project's
  logs first and reads the rulings that stand from it (`since.standing`); where the
  index can't be brought up, the logs answer. With `every`, or with `full` for the
  fields the index doesn't keep (`said`, `said_from`, `record`), it folds the logs.
- `search_logs(project, rounds_dir, query, every=False)`: the logs as they stand, each
  read and folded, and nothing written, the index included.
- `hits(logs, query, every=False)`: the search over logs already read (`Log`).

It writes no log. `tags_in_use` lists the tags a project's rulings and questions carry,
whether the rulings stand or not (`tag_listing` for one project or every one), and
`new_tags` which tags of one ruling no other ruling or question of the project carried
before.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from moxi import store, words

from . import corrections, folders, index, log, ruling, since, tagging
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, Refused, Unmet, Unreadable

#: The status a hit of the register shows, where a round's hit shows its round's.
REGISTER = "register"
#: The fix for a search given nothing to search by.
NOTHING_FIX = "give words, --tags LIST or --untagged"
#: The fix for query words with no word in them.
NO_WORDS_FIX = "give words with letters or digits, or search by --tags LIST"


def has_words(text: str | None) -> bool:
    """Whether `text` counts as a search by words: it cuts to at least one word
    (`moxi.words.cut`). Text of punctuation and spaces alone does not."""
    return isinstance(text, str) and bool(words.cut(text))


@dataclass(frozen=True)
class Query:
    """What a search looks for: `words`, folded, each to start a word of the ruling;
    `tags`, any of which a ruling carries; and `untagged`, every ruling that stands with
    none. A query with none of the three finds nothing."""

    words: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    untagged: bool = False

    def data(self) -> dict:
        return {"words": list(self.words), "tags": list(self.tags),
                "untagged": self.untagged}


def query(text: str | Sequence[str] | None = None,
          tags: str | Sequence[str] | None = None, *, untagged: bool = False) -> Query:
    """A `Query` from words as given (one text, or several joined by spaces), tags (a
    comma-separated list, or a list) and `untagged`. None or an empty list gives no
    words, or no tags. Raises `BadArgument` when words were given and none of them
    holds a word (`has_words`), when a text of tags names none, and when nothing at all
    was given."""
    if text is not None and not isinstance(text, str):
        text = " ".join(text) if text else None
    if text is not None and not has_words(text):
        raise BadArgument(f"the words {text!r} hold no letter or digit, so they search "
                          "for nothing", NO_WORDS_FIX)
    if isinstance(tags, (list, tuple)) and not tags:
        tags = None
    if tags is None:
        wanted: tuple[str, ...] = ()
    else:
        wanted = (tagging.parse(tags) if isinstance(tags, str)
                  else tagging.checked(list(tags)))
        if not wanted:
            raise BadArgument("--tags names no tag", "give one or more tags, a,b")
    found = Query(words.cut(text) if text is not None else (), wanted, untagged)
    if not (found.words or found.tags or found.untagged):
        raise BadArgument("nothing is given to search for", NOTHING_FIX)
    return found


# -- what the search reads of a ruling -------------------------------------------------------

@dataclass(frozen=True)
class _Said:
    """What a ruling is matched by: its sentence, its tags and its question's sentence."""

    text: str | None
    tags: tuple[str, ...]
    asked: str | None

    def tokens(self) -> tuple[str, ...]:
        return words.cut(" ".join(part for part in (self.text, *self.tags, self.asked)
                                  if part))


@dataclass(frozen=True)
class Entry:
    """One ruling as the search reads it: its `id` in its log, its `kind`, what it is
    matched by (`text`, `tags`, `asked`), when it was recorded, the question it answers,
    what replaced or took it back, and `replaced`, what each ruling replaced on the way
    to it is matched by. `record`, `said` and `said_from` are None where the index
    answered."""

    id: str
    kind: str | None
    text: str | None
    tags: tuple[str, ...]
    asked: str | None
    at: str
    question: str | None = None
    record: str | None = None
    said: str | None = None
    said_from: str | None = None
    replaced_by: str | None = None
    revoked_by: str | None = None
    replaced: tuple[_Said, ...] = ()

    @property
    def stands(self) -> bool:
        return self.replaced_by is None and self.revoked_by is None

    @property
    def own(self) -> _Said:
        return _Said(self.text, self.tags, self.asked)


def _entries_of_state(state: states.State, *, every: bool) -> tuple[Entry, ...]:
    """The rulings of a folded log as entries: the ones that stand, or with `every`
    all of them."""
    chains = since.replaced_into(state)
    found = []
    for one in state.rulings:
        if one.id is None or not (every or corrections.stands(one)):
            continue
        found.append(Entry(
            one.id, one.kind, since.sentence(one), one.tags, since.asked(state, one),
            one.at, one.question, one.record, one.said, one.said_from, one.replaced_by,
            one.revoked_by,
            tuple(_Said(since.sentence(earlier), earlier.tags, since.asked(state, earlier))
                  for earlier in chains.get(one.id, ()))))
    return tuple(found)


def _entries_of_items(items: Iterable[index.Item]) -> tuple[Entry, ...]:
    """The rulings that stand, as the index's `standing` items keep them."""
    found = []
    for item in items:
        body = item.body
        found.append(Entry(
            item.id, body.get("kind"), body.get("text"), tagging.of(body),
            body.get("asked"), str(body.get("at") or ""), body.get("question"),
            replaced=tuple(_Said(one.get("text"), tagging.of(one), one.get("asked"))
                           for one in body.get("replaced") or ()
                           if isinstance(one, Mapping))))
    return tuple(found)


@dataclass(frozen=True)
class Log:
    """One log as the search reads it: `name`, the round's `<project>/<slug>` or the
    project's key for its register, the round's `status` (`REGISTER` for the register),
    when the round `opened` (empty for the register) and its rulings, in the log's
    order."""

    name: str
    status: str
    opened: str
    entries: tuple[Entry, ...]

    @property
    def is_register(self) -> bool:
        return "/" not in self.name

    def hit_id(self, ruling_id: str) -> str:
        """A ruling of this log as a hit names it: `S<n>`, or `<project>/<slug>:C<n>`."""
        return ruling_id if self.is_register else f"{self.name}:{ruling_id}"

    @classmethod
    def of_state(cls, name: str, state: states.State, *, every: bool = True) -> Log:
        """The log `name` from its folded `state`: every ruling, or only the ones that
        stand when `every` is false."""
        opened = "" if "/" not in name or not state.history else str(
            state.history[0].get("at") or "")
        return cls(name, REGISTER if "/" not in name else str(state.status or ""), opened,
                   _entries_of_state(state, every=every))


def _in_order(logs: Iterable[Log]) -> list[Log]:
    """The register first, then the rounds by when each opened, then by name."""
    return sorted(logs, key=lambda one: (not one.is_register, one.opened, one.name))


# -- the search ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Hit:
    """A ruling found: its `id` as a hit names it (`S<n>` or `<project>/<slug>:C<n>`),
    the `log` that holds it, that round's `status` (`REGISTER` for the register), its
    tags, sentence, when it was recorded, the pointer to the operator's word and the
    words kept with it and where they came from (`said_from`, as the ruling's event
    says; each None where the index answered), the question it answers and
    that question's sentence, and, for one that no longer stands, the hit id of what
    replaced or took it back."""

    id: str
    log: str
    status: str
    tags: tuple[str, ...]
    text: str | None
    at: str
    record: str | None = None
    said: str | None = None
    said_from: str | None = None
    question: str | None = None
    asked: str | None = None
    replaced_by: str | None = None
    revoked_by: str | None = None

    def data(self) -> dict:
        return {"id": self.id, "log": self.log, "status": self.status,
                "tags": list(self.tags), "text": self.text, "at": self.at,
                "record": self.record, "said": self.said, "said_from": self.said_from,
                "question": (None if self.question is None
                             else {"id": self.question, "text": self.asked}),
                "replaced_by": self.replaced_by, "revoked_by": self.revoked_by}


def _matches_words(said: _Said, wanted: tuple[str, ...]) -> bool:
    tokens = said.tokens()
    return all(any(token.startswith(word) for token in tokens) for word in wanted)


def _matches(said: _Said, wanted: Query) -> bool:
    """Whether one ruling, on its own, matches the query's words or its tags."""
    return bool((wanted.words and _matches_words(said, wanted.words))
                or (wanted.tags and set(said.tags) & set(wanted.tags)))


def _found(entry: Entry, wanted: Query) -> bool:
    if entry.kind != ruling.SUBSTANCE:
        return False
    if entry.stands:
        return (_matches(entry.own, wanted)
                or any(_matches(one, wanted) for one in entry.replaced)
                or (wanted.untagged and not entry.tags))
    return _matches(entry.own, wanted) or (wanted.untagged and not entry.tags)


def _hit(held: Log, entry: Entry) -> Hit:
    return Hit(held.hit_id(entry.id), held.name, held.status, entry.tags, entry.text,
               entry.at, entry.record, entry.said, entry.said_from, entry.question,
               entry.asked,
               None if entry.replaced_by is None else held.hit_id(entry.replaced_by),
               None if entry.revoked_by is None else held.hit_id(entry.revoked_by))


def hits(logs: Iterable[Log], wanted: Query, *, every: bool = False) -> tuple[Hit, ...]:
    """The rulings of `logs` that `wanted` finds, in log order (the register first,
    then the rounds by when they opened). A ruling that stands is found when it, or a
    ruling replaced on the way to it, matches; with `every`, a ruling that no longer
    stands is found when it matches on its own. Reads nothing but `logs`."""
    found = []
    for held in _in_order(logs):
        found += [_hit(held, entry) for entry in held.entries
                  if (every or entry.stands) and _found(entry, wanted)]
    return tuple(found)


@dataclass(frozen=True)
class Found:
    """A search's answer: the project, the query, whether replaced and taken back
    rulings were asked for (`every`), the hits, and a line for each log that can't be
    read, whose rulings are not searched."""

    project: str
    query: Query
    every: bool
    hits: tuple[Hit, ...]
    unreadable: tuple[str, ...] = ()

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(one.id for one in self.hits)

    def data(self) -> dict:
        return {"project": self.project, "query": self.query.data(), "all": self.every,
                "hits": [one.data() for one in self.hits], "count": len(self.hits),
                "unreadable": list(self.unreadable)}


def read_logs(project: str, rounds_dir: Path) -> tuple[list[Log], list[str]]:
    """Every log of the project `project`, whose rounds folder is `rounds_dir`, read
    and folded as it stands, with every ruling, and a line for each log that can't be
    read. Writes nothing."""
    rounds_dir = Path(rounds_dir)
    found, unreadable = [], []
    try:
        found.append(Log.of_state(project, states.fold(
            log.read(log.project_log(rounds_dir)))))
    except NoLog:
        pass
    except Unreadable as exc:
        unreadable.append(exc.reason)
    for slug in folders.slugs(rounds_dir):
        try:
            events = log.read_round(log.round_log(rounds_dir / slug))
        except NoLog:  # removed since the folder was listed
            continue
        except Unreadable as exc:
            unreadable.append(exc.reason)
            continue
        found.append(Log.of_state(f"{project}/{slug}", states.fold(events)))
    return found, unreadable


def search_logs(project: str, rounds_dir: Path, wanted: Query, *,
                every: bool = False) -> Found:
    """The search over the logs of the project `project` (its key, as the projects
    list stores it) in the rounds folder `rounds_dir`, each read and folded as it
    stands now. Writes nothing, the index included."""
    logs, unreadable = read_logs(project, rounds_dir)
    return Found(project, wanted, every, hits(logs, wanted, every=every),
                 tuple(unreadable))


def _opened(path: Path) -> str:
    """When the round whose log is `path` opened, from its first line; empty when that
    can't be read."""
    try:
        with open(path, "rb") as fh:
            first = json.loads(fh.readline())
    except (OSError, ValueError):
        return ""
    return str(first.get("at") or "") if isinstance(first, dict) else ""


def _summaries(project: str, rounds_dir: Path, *,
               refresh: bool) -> list[index.Summary]:
    """The project's own log and each of its rounds as the index answers for them,
    brought up to the logs first unless `refresh` is false or the index can't be
    written, when the logs answer where its rows are behind."""
    if refresh:
        try:
            found = [index.refresh(project, rounds_dir)]
            for slug in folders.slugs(rounds_dir):
                try:
                    found.append(index.refresh(project, rounds_dir, slug))
                except NoLog:  # removed since the folder was listed
                    continue
            return found
        except (sqlite3.Error, OSError, store.StoreError):
            # The index is a cache: what can't be brought up to date is read from the
            # logs.
            pass
    return [index.read(project, rounds_dir), *index.rounds(project, rounds_dir)]


def _from_index(project: str, rounds_dir: Path, *,
                refresh: bool) -> tuple[list[Log], list[str]]:
    found, unreadable = [], []
    for summary in _summaries(project, Path(rounds_dir), refresh=refresh):
        if summary.unreadable is not None:
            unreadable.append(summary.unreadable.reason)
            continue
        entries = _entries_of_items(summary.of(index.STANDING))
        if summary.slug is None:
            found.append(Log(project, REGISTER, "", entries))
        else:
            found.append(Log(summary.name, str(summary.status or ""),
                             _opened(log.round_log(summary.log_dir)), entries))
    return found, unreadable


def home_of(project: str, settings=None) -> folders.Home:
    """The project the search is over, by its key. Refuses a round's name: the search
    reads every round of a project."""
    if not isinstance(project, str) or not project.strip():
        raise BadArgument("the project to search has no name", "name a project by its key")
    if "/" in project:
        raise Refused([Unmet(
            f"{project} is a round, and the search reads every round of a project and "
            "its register", f"moxi rounds search {project.partition('/')[0]} ...")])
    return folders.home(project, own.load() if settings is None else settings)


def search(project: str, wanted: Query, *, every: bool = False, full: bool = False,
           settings=None, refresh: bool = True) -> Found:
    """The search over every log of the project `project`, by its key. The index is
    brought up to the project's logs first, unless `refresh` is false, and the rulings
    that stand are read from it, the logs answering where it is behind. With `every`
    or `full` the logs are folded: the index keeps neither the rulings that no longer
    stand nor `said` and `record`. Writes no log."""
    home = home_of(project, settings)
    if every or full:
        if refresh:
            _summaries(home.project, home.rounds_dir, refresh=True)
        return search_logs(home.project, home.rounds_dir, wanted, every=every)
    logs, unreadable = _from_index(home.project, home.rounds_dir, refresh=refresh)
    return Found(home.project, wanted, every, hits(logs, wanted, every=False),
                 tuple(unreadable))


def as_text(found: Found) -> str:
    """The hits as lines: a block per hit, its id, status and tags on the first line,
    its sentence indented under it, and what replaced or took back one that no longer
    stands; then a line that counts them."""
    lines = []
    for one in found.hits:
        lines.append(f"{one.id}   {one.status}   tags: {tagging.shown(one.tags)}")
        lines.append(f"  {one.text}")
        if one.replaced_by is not None:
            lines.append(f"  replaced by {one.replaced_by}")
        if one.revoked_by is not None:
            lines.append(f"  taken back by {one.revoked_by}")
    if found.unreadable:
        lines += ["logs that can't be read, whose rulings are not searched:",
                  *(f"  {reason}" for reason in found.unreadable)]
    count = len(found.hits)
    lines.append(f"{count} ruling{'' if count == 1 else 's'} found in {found.project}")
    return "\n".join(lines) + "\n"


def as_json(found: Found) -> str:
    """The search's answer as JSON text, ending in a line break."""
    return json.dumps(found.data(), indent=2, ensure_ascii=False) + "\n"


# -- the tags in use -------------------------------------------------------------------------

@dataclass(frozen=True)
class TagUse:
    """One tag in use in a project: how many of its rulings carry it, whether they
    stand or not, and how many of its questions."""

    tag: str
    rulings: int
    questions: int

    def data(self) -> dict:
        return {"tag": self.tag, "rulings": self.rulings, "questions": self.questions}


@dataclass(frozen=True)
class Carriers:
    """Who carries each tag in a project: per tag, each ruling and question that does,
    as `(log, id)`, and a line for each log that can't be read."""

    rulings: Mapping[str, frozenset[tuple[str, str]]] = field(default_factory=dict)
    questions: Mapping[str, frozenset[tuple[str, str]]] = field(default_factory=dict)
    unreadable: tuple[str, ...] = ()


def carriers(project: str, rounds_dir: Path) -> Carriers:
    """Who carries each tag in the logs of the project `project` in the rounds folder
    `rounds_dir`, as they stand: every ruling, whether it stands or not and of any
    kind, and every question. Writes nothing."""
    rounds_dir = Path(rounds_dir)
    rulings: dict[str, set] = {}
    asked: dict[str, set] = {}
    unreadable = []
    held = [(project, log.project_log(rounds_dir), log.read)]
    held += [(f"{project}/{slug}", log.round_log(rounds_dir / slug), log.read_round)
             for slug in folders.slugs(rounds_dir)]
    for name, path, read in held:
        try:
            folded = states.fold(read(path))
        except NoLog:
            continue
        except Unreadable as exc:
            unreadable.append(exc.reason)
            continue
        for one in folded.rulings:
            for tag in one.tags:
                rulings.setdefault(tag, set()).add((name, str(one.id)))
        for one in folded.questions:
            for tag in one.tags:
                asked.setdefault(tag, set()).add((name, str(one.id)))
    return Carriers({tag: frozenset(found) for tag, found in rulings.items()},
                    {tag: frozenset(found) for tag, found in asked.items()},
                    tuple(unreadable))


def tags_in_use(project: str, rounds_dir: Path) -> tuple[tuple[TagUse, ...], tuple[str, ...]]:
    """Every tag a ruling or a question of the project carries, by name, with how many
    of each carry it, and a line for each log that can't be read. Writes nothing."""
    found = carriers(project, rounds_dir)
    names = sorted(set(found.rulings) | set(found.questions))
    return (tuple(TagUse(tag, len(found.rulings.get(tag, ())),
                         len(found.questions.get(tag, ()))) for tag in names),
            found.unreadable)


@dataclass(frozen=True)
class TagListing:
    """The tags in use in each project of a listing (`found`, each `(project, uses)`), a
    line for each log that can't be read, and one for each project whose rounds folder
    can't be worked out."""

    found: tuple[tuple[str, tuple[TagUse, ...]], ...]
    unreadable: tuple[str, ...] = ()
    unplaced: tuple[str, ...] = ()

    def data(self) -> dict:
        return {"projects": [{"project": project, "tags": [one.data() for one in uses]}
                             for project, uses in self.found],
                "unreadable": list(self.unreadable), "unplaced": list(self.unplaced)}


def tag_listing(project: str | None = None, *, settings=None) -> TagListing:
    """The tags in use in every project, or in `project` alone (`tags_in_use`). Refuses
    a round's name: tags are listed for a project. Writes nothing."""
    settings = own.load() if settings is None else settings
    if project is not None:
        if "/" in project:
            raise Refused([Unmet(
                f"{project} is a round, and the tags in use are listed for a project, "
                "all its rounds and its register",
                f"moxi rounds list {project.partition('/')[0]} --tags")])
        homes, unplaced = [home_of(project, settings)], ()
    else:
        homes, unresolved = folders.homes(settings)
        unplaced = tuple(error.reason for error in unresolved)
    found, unreadable = [], []
    for home in homes:
        uses, bad = tags_in_use(home.project, home.rounds_dir)
        found.append((home.project, uses))
        unreadable += bad
    return TagListing(tuple(found), tuple(unreadable), unplaced)


def _counted(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"


def tag_listing_as_text(listing: TagListing) -> str:
    """The tags in use as lines: each project's key, then a line per tag with how many
    rulings and questions carry it."""
    lines = []
    for project, uses in listing.found:
        if not uses:
            lines.append(f"no tag is in use in {project}")
            continue
        lines.append(project)
        width = max(len(one.tag) for one in uses)
        for one in uses:
            counts = [_counted(one.rulings, "ruling")] if one.rulings else []
            if one.questions:
                counts.append(_counted(one.questions, "question"))
            lines.append(f"  {one.tag.ljust(width)}   {', '.join(counts)}")
    if not listing.found:
        lines.append("no project to list the tags of")
    if listing.unreadable:
        lines += ["logs that can't be read, whose tags are not listed:",
                  *(f"  {reason}" for reason in listing.unreadable)]
    if listing.unplaced:
        lines += ["projects whose rounds folder can't be worked out:",
                  *(f"  {reason}" for reason in listing.unplaced)]
    return "\n".join(lines) + "\n"


def new_tags(project: str, rounds_dir: Path, tags: Iterable[str], *, log_name: str,
             ruling_id: str, had: Iterable[str] = ()) -> tuple[str, ...]:
    """The tags of `tags`, those of the ruling `ruling_id` of the log `log_name`, that
    are new to the project: no other ruling or question of it carries them, and the
    ruling itself did not carry them before (`had`). Reads the logs as they stand, the
    ruling's own write included, and writes nothing."""
    found = carriers(project, rounds_dir)
    this = (log_name, ruling_id)
    had = set(had)
    return tuple(tag for tag in tags
                 if tag not in had and not (found.rulings.get(tag, frozenset()) - {this})
                 and not found.questions.get(tag))


__all__ = [
    # keep-sorted start
    "Carriers",
    "Entry",
    "Found",
    "Hit",
    "Log",
    "NOTHING_FIX",
    "NO_WORDS_FIX",
    "Query",
    "REGISTER",
    "TagListing",
    "TagUse",
    "as_json",
    "as_text",
    "carriers",
    "has_words",
    "hits",
    "home_of",
    "new_tags",
    "query",
    "read_logs",
    "search",
    "search_logs",
    "tag_listing",
    "tag_listing_as_text",
    "tags_in_use",
    # keep-sorted end
]
