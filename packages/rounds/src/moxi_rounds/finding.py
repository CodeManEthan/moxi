"""The one look: find ideas, open rounds, ended rounds, put-off items, waiting small
fixes and open questions together, across every project or in one.

`find(words, project=...)` matches any of the words, cut and folded by `moxi.words.cut`,
against the words kept in rounds' index: names, descriptions, the person's words, notes,
questions and rulings. Rows with the most matched words come first, at most `LIMIT` (8)
rows are shown, and `Found.total` counts every match. With no words given, it returns
the newest ideas left open.

Each row says where the thing stands. `standing_of` is the one place that answers for a
round or idea from what the index holds today, so a shared standing reader can take its
place in one line.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from moxi import times
from moxi import words as word_cut

# keep-sorted start
from . import folders
from . import index
from . import later
from . import questions
from . import reaching
from . import settings as own
from . import small_fixes
from . import state as states
from .errors import BadArgument
from .errors import Refused
from .errors import Unmet
# keep-sorted end

#: The most rows shown in one answer; `Found.total` counts every match.
LIMIT = 8

#: The kinds of rows `find` returns.
IDEA = "idea"
ROUND = "round"
LATER = "later"
FIX = "fix"
QUESTION = "question"

_DESIGN_STEPS = frozenset({"design"})
_CHECK_STEPS = frozenset({"verify", "check", "recheck"})
_BUILD_STEPS = frozenset({"build", "commission", "check_build", "finish"})

#: Common function words left out when judging whether two entries share most words.
_STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "could", "do",
    "does", "for", "from", "has", "have", "in", "into", "is", "it", "its", "my",
    "not", "of", "on", "or", "our", "should", "that", "the", "their", "them", "they",
    "this", "to", "want", "was", "we", "will", "with", "would", "you", "your",
})
#: Kinds of standing work entries checked for doubles.
_DOUBLE_KINDS = frozenset({IDEA, ROUND, LATER, FIX})


@dataclass(frozen=True)
class Hit:
    """One row `find` found: its `kind` (`IDEA`, `ROUND`, `LATER`, `FIX` or `QUESTION`),
    its `name`, its `project`, where it `stands`, its one-line `description` where it
    has one, the distinct query words that `matched`, how many were `exact` word
    matches, its round's `status` (None for non-round items) and `at`, the stamp used
    to break ties."""

    kind: str
    name: str
    project: str
    standing: str
    description: str | None = None
    matched: tuple[str, ...] = ()
    exact: int = 0
    status: str | None = None
    at: str = ""

    def data(self) -> dict:
        return {
            "kind": self.kind,
            "name": self.name,
            "project": self.project,
            "standing": self.standing,
            "description": self.description,
            "status": self.status,
            "matched": list(self.matched),
        }


@dataclass(frozen=True)
class Found:
    """The answer of `find`: the folded query `words`, the `project` narrowed to (or
    None for all), the top `hits` (at most `LIMIT`), the `total` number of matches, and
    lines for any unreadable log or unplaced project."""

    words: tuple[str, ...]
    project: str | None
    hits: tuple[Hit, ...]
    total: int
    unreadable: tuple[str, ...] = ()
    unplaced: tuple[str, ...] = ()

    def data(self) -> dict:
        return {
            "words": list(self.words),
            "project": self.project,
            "hits": [one.data() for one in self.hits],
            "count": len(self.hits),
            "total": self.total,
            "unreadable": list(self.unreadable),
            "unplaced": list(self.unplaced),
        }


def standing_of(summary: index.Summary, *, now_s: float | None = None) -> str:
    """Where the round or idea `summary` stands, from what the index holds today.
    Kept in one place so a shared standing helper can replace it in one line."""
    now_s = time.time() if now_s is None else now_s
    waits = _open_questions_tail(summary)
    if summary.status == states.IDEA:
        base = _idea_standing(summary, now_s=now_s)
        return f"{base}{waits}"
    if summary.status == states.DROPPED:
        ended = summary.ended or {}
        taken_into = ended.get("taken_into")
        if taken_into:
            return f"dropped, taken into {taken_into}"
        at = ended.get("at")
        return f"dropped {times.date(at)}" if at else "dropped"
    if summary.status == states.CLOSED:
        off = _open_switch_names(summary)
        if off:
            at = (summary.ended or {}).get("at")
            if at:
                return f"landed {times.date(at)}, still off: {off}"
            return f"landed, still off: {off}"
        fin = next((item.body for item in summary.of(index.FINISHED)
                    if item.id == "line"), None)
        if fin is not None and fin.get("ready_at") and not fin.get("off"):
            return "on, not told yet"
        return "done"
    # Open round.
    off_landed = _open_switch_names(summary, landed_only=True)
    open_builds = summary.of(index.BUILD)
    if off_landed and not open_builds and summary.landings:
        return f"landed, still off: {off_landed}{waits}"
    step_body = next((item.body for item in summary.of(index.STEP)), None)
    step = None if step_body is None else step_body.get("step")
    if step in _DESIGN_STEPS:
        base = "being designed"
    elif step in _CHECK_STEPS:
        base = "design being checked"
    elif step in _BUILD_STEPS or open_builds:
        base = "being built"
    elif step:
        base = f"open ({step})"
    else:
        base = "open"
    return f"{base}{waits}"


def _idea_standing(summary: index.Summary, *, now_s: float) -> str:
    entry = next((item.body for item in summary.of(index.IDEA)), {})
    until = entry.get("later_until")
    if isinstance(until, str) and _is_future(until, now_s):
        return f"later, until {times.moment(until)}"
    so_far = entry.get("so_far")
    next_up = entry.get("next")
    description = entry.get("description") or summary.description
    if so_far and next_up:
        return f"idea: {so_far}. Next: {next_up}"
    if so_far:
        return f"idea: {so_far}"
    if next_up:
        return f"idea. Next: {next_up}"
    if description:
        return f"idea: {description}"
    return "idea"


def _is_future(until: str, now_s: float) -> bool:
    try:
        return now_s < times.read_local(until)
    except (TypeError, ValueError):
        return False


def _open_switch_names(summary: index.Summary, *, landed_only: bool = False) -> str:
    names = []
    for item in summary.of(index.SWITCH):
        body = item.body
        if body.get("turned") or body.get("answer") == "off":
            continue
        if landed_only and not body.get("landed"):
            continue
        label = body.get("key") or body.get("what") or item.id
        if label:
            names.append(str(label))
    return ", ".join(names)


def _open_questions_tail(summary: index.Summary) -> str:
    ids = [item.id for item in summary.of(index.QUESTION)
           if item.body.get("state") == questions.OPEN]
    return f", waits for you: {', '.join(ids)}" if ids else ""


def _parse_words(raw: str | Sequence[str] | None) -> tuple[str, ...]:
    if raw is None:
        return ()
    text = raw if isinstance(raw, str) else " ".join(raw)
    if not text.strip():
        return ()
    cut = word_cut.cut(text)
    if not cut:
        raise BadArgument(
            f"the words {text!r} hold no letter or digit, so they find nothing",
            "give words with letters or digits")
    return cut


def _homes(project: str | None, settings) -> tuple[list[folders.Home], tuple[str, ...]]:
    if project is not None:
        if not isinstance(project, str) or not project.strip():
            raise BadArgument("the project to find in has no name",
                              "name a project by its key")
        if "/" in project:
            raise Refused([Unmet(
                f"{project} is a round, and find reads a project or all projects",
                f"moxi rounds find --project {project.partition('/')[0]} ...")])
        return [folders.home(project, settings)], ()
    homes, unresolved = folders.homes(settings)
    return list(homes), tuple(error.reason for error in unresolved)


def _fix_is_waiting(body: Mapping, searched: index.WordSearch) -> bool:
    """Whether a `FIX` item from the index currently waits on the small fixes list."""
    if body.get("state") == small_fixes.WAITING:
        return True
    group_round = body.get("round")
    if not isinstance(group_round, str) or "/" not in group_round:
        return False
    group_proj, _, group_slug = group_round.partition("/")
    summary = searched.rounds.get((group_proj, group_slug))
    if summary is None:
        return False
    if summary.landings or any(item.body.get("finished")
                               for item in summary.of(index.STAGE)):
        return False
    if states.ended(summary.status):
        return True
    # A group whose build was dropped has a recorded build span and no open build.
    if summary.of(index.SPAN) and not summary.of(index.BUILD):
        return True
    return False


def _question_is_open(body: Mapping, searched: index.WordSearch) -> bool:
    state_word = body.get("state")
    if state_word == questions.OPEN:
        return True
    if state_word == questions.PARKED:
        until = body.get("until")
        if isinstance(until, str) and until.startswith(questions.UNTIL_ROUND):
            other = until[len(questions.UNTIL_ROUND):]
            other_proj, _, other_slug = other.partition("/")
            summary = searched.rounds.get((other_proj, other_slug))
            if summary is not None and summary.status == states.CLOSED:
                return True
    return False


def _later_standing(body: Mapping) -> str:
    text = str(body.get("text") or "")
    if body.get("state") == later.DUE_STATE:
        why = body.get("reason") or body.get("why") or "due"
        return f"put off, due ({why}): {text}"
    waits = ", ".join(reaching.said(one) for one in body.get("until") or ())
    prefix = f"put off, waiting for {waits}" if waits else "put off"
    return f"{prefix}: {text}" if text else prefix


def _fix_standing(body: Mapping) -> str:
    packages = ", ".join(str(one) for one in body.get("packages") or ())
    text = str(body.get("text") or "")
    where = f" ({packages})" if packages else ""
    return f"waiting small fix{where}: {text}" if text else f"waiting small fix{where}"


def _question_standing(body: Mapping, slug: str | None, project: str) -> str:
    text = str(body.get("text") or "")
    where = f" on {project}/{slug}" if slug is not None else ""
    return (f"open question{where}, waits for you: {text}"
            if text else f"open question{where}, waits for you")


def _rank_key(hit: Hit, *, by_newest: bool) -> tuple:
    if by_newest:
        return (0 if not hit.standing.startswith("later") else 1,
                _neg_stamp(hit.at), hit.name)
    ended = 1 if states.ended(hit.status) else 0
    kind_order = {IDEA: 0, ROUND: 0, LATER: 1, FIX: 1, QUESTION: 2}.get(hit.kind, 3)
    return (-len(hit.matched), -hit.exact, ended, kind_order, hit.name)


def _neg_stamp(stamp: str) -> str:
    """Invert an ISO stamp's ASCII order so newer timestamps sort first."""
    return "".join(chr(255 - ord(ch)) if ord(ch) < 255 else ch for ch in stamp)


def _build_hits(searched: index.WordSearch, *, now_s: float,
                no_words: bool) -> list[Hit]:
    hits: list[Hit] = []
    for match in searched.matches:
        if match.kind == index.ROUND and match.slug is not None:
            summary = searched.rounds.get((match.project, match.slug))
            if summary is None:
                continue
            is_idea = summary.status == states.IDEA
            entry = (next((item.body for item in summary.of(index.IDEA)), {})
                     if is_idea else {})
            at = str(entry.get("at") or (summary.ended or {}).get("at") or "")
            hits.append(Hit(
                kind=IDEA if is_idea else ROUND,
                name=summary.name,
                project=summary.project,
                standing=standing_of(summary, now_s=now_s),
                description=entry.get("description") or summary.description,
                matched=match.matched,
                exact=match.exact,
                status=summary.status,
                at=at))
        elif match.kind == index.LATER and match.slug is None:
            proj = searched.projects.get(match.project)
            item = (None if proj is None else
                    next((one for one in proj.of(index.LATER) if one.id == match.id),
                         None))
            if item is None:
                continue
            hits.append(Hit(
                kind=LATER,
                name=f"{match.project}:{match.id}",
                project=match.project,
                standing=_later_standing(item.body),
                description=item.body.get("text"),
                matched=match.matched,
                exact=match.exact,
                at=str(item.body.get("at") or "")))
        elif match.kind == index.FIX and match.slug is None:
            proj = searched.projects.get(match.project)
            item = (None if proj is None else
                    next((one for one in proj.of(index.FIX) if one.id == match.id),
                         None))
            if item is None or not _fix_is_waiting(item.body, searched):
                continue
            hits.append(Hit(
                kind=FIX,
                name=f"{match.project}:{match.id}",
                project=match.project,
                standing=_fix_standing(item.body),
                description=item.body.get("text"),
                matched=match.matched,
                exact=match.exact,
                at=str(item.body.get("added_at") or "")))
        elif match.kind == index.QUESTION:
            holder = (searched.projects.get(match.project) if match.slug is None
                      else searched.rounds.get((match.project, match.slug)))
            if holder is None or states.ended(holder.status):
                continue
            item = next((one for one in holder.of(index.QUESTION)
                         if one.id == match.id), None)
            if item is None or not _question_is_open(item.body, searched):
                continue
            holder_name = (match.project if match.slug is None
                           else f"{match.project}/{match.slug}")
            hits.append(Hit(
                kind=QUESTION,
                name=f"{holder_name}:{match.id}",
                project=match.project,
                standing=_question_standing(item.body, match.slug, match.project),
                description=item.body.get("text"),
                matched=match.matched,
                exact=match.exact,
                at=str(item.body.get("asked_at") or "")))
    hits.sort(key=lambda one: _rank_key(one, by_newest=no_words))
    return hits


def find(words: str | Sequence[str] | None = None, *, project: str | None = None,
         limit: int = LIMIT, settings=None, refresh: bool = True,
         now_s: float | None = None, env=None) -> Found:
    """Find ideas, open rounds, ended rounds, put-off items, waiting small fixes and
    open questions matching any word in `words`, across every project or in `project`.
    Returns at most `limit` rows, best matches first, with `Found.total` counting all
    matches. With no words, returns the newest ideas left open."""
    wanted = _parse_words(words)
    settings = own.load() if settings is None else settings
    homes, unplaced = _homes(project, settings)
    now_s = time.time() if now_s is None else now_s
    searched = index.search_words(homes, wanted, refresh=refresh, env=env)
    all_hits = _build_hits(searched, now_s=now_s, no_words=not wanted)
    shown = tuple(all_hits[:limit]) if limit >= 0 else tuple(all_hits)
    key = homes[0].project if project is not None and homes else None
    return Found(
        words=wanted,
        project=key,
        hits=shown,
        total=len(all_hits),
        unreadable=searched.unreadable,
        unplaced=unplaced)


def content_words(text: str) -> tuple[str, ...]:
    """The meaningful folded words of `text` for the double look: stop words and
    single-character words are dropped unless fewer than two words remain, in which
    case every word `moxi.words.cut` gives is kept."""
    all_words = word_cut.cut(text)
    meaningful = tuple(one for one in all_words
                       if len(one) > 1 and one not in _STOP_WORDS)
    return meaningful if len(meaningful) >= 2 else all_words


def is_most(matched: int, total: int) -> bool:
    """Whether `matched` is strictly more than half of `total` (`matched * 2 > total`)."""
    return total > 0 and matched * 2 > total


def doubles(project: str, text: str, *, exclude: str | None = None,
            settings=None, now_s: float | None = None, refresh: bool = True,
            env=None) -> tuple[Hit, ...]:
    """Standing entries in `project` (ideas, open rounds, put-off items and waiting
    small fixes) that share most of the content words of `text`, found by `find`'s own
    look over `project`."""
    query_words = content_words(text)
    if not query_words:
        return ()
    found = find(query_words, project=project, limit=-1, settings=settings,
                 refresh=refresh, now_s=now_s, env=env)
    return tuple(
        hit for hit in found.hits
        if hit.name != exclude
        and hit.kind in _DOUBLE_KINDS
        and not states.ended(hit.status)
        and is_most(len(hit.matched), len(query_words)))


def idea_doubles(project: str, entries: Sequence[tuple[str, str]], *,
                 settings=None, now_s: float | None = None,
                 refresh: bool = False, env=None) -> dict[str, tuple[str, ...]]:
    """For each idea `(name, text)` of `project`, the names of other ideas in `entries`
    that the double look calls the same, symmetric across each pair."""
    if len(entries) < 2:
        return {}
    names = {name for name, _text in entries}
    links: dict[str, set[str]] = {}
    for name, text in entries:
        for hit in doubles(project, text, exclude=name, settings=settings,
                           now_s=now_s, refresh=refresh, env=env):
            if hit.kind == IDEA and hit.name in names:
                links.setdefault(name, set()).add(hit.name)
                links.setdefault(hit.name, set()).add(name)
    return {name: tuple(sorted(others)) for name, others in links.items()}


def as_text(found: Found) -> str:
    """Format `found` as aligned rows, each with where it stands, then a count line."""
    lines: list[str] = []
    if found.hits:
        width = max(len(one.name) for one in found.hits)
        for one in found.hits:
            lines.append(f"{one.name.ljust(width)}   {one.standing}")
    if found.unreadable:
        lines += ["logs that can't be read, not searched:",
                  *(f"  {reason}" for reason in found.unreadable)]
    if found.unplaced:
        lines += ["projects whose rounds folder can't be worked out:",
                  *(f"  {reason}" for reason in found.unplaced)]
    where = f" in {found.project}" if found.project is not None else ""
    if found.total > len(found.hits):
        lines.append(f"showing {len(found.hits)} of {found.total} matches{where}")
    else:
        word = "match" if found.total == 1 else "matches"
        lines.append(f"{found.total} {word} found{where}")
    return "\n".join(lines) + "\n"


def as_json(found: Found) -> str:
    """Format `found` as JSON text, ending in a line break."""
    return json.dumps(found.data(), indent=2, ensure_ascii=False) + "\n"


__all__ = [
    # keep-sorted start
    "FIX",
    "Found",
    "Hit",
    "IDEA",
    "LATER",
    "LIMIT",
    "QUESTION",
    "ROUND",
    "as_json",
    "as_text",
    "content_words",
    "doubles",
    "find",
    "idea_doubles",
    "is_most",
    "standing_of",
    # keep-sorted end
]
