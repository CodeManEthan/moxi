"""Weigh a prompt against past sessions: `weigh(text)` and `note(weighing)`.

`weigh` returns a `Weighing`: the parts of the prompt that came up in 2 or more past
sessions (`parts`, at most 5), the units that came up in none or one (`new`, at most 4),
how many parts came up in so many sessions that a count says nothing (`common`), the
two past sessions closest to the prompt (`closest`), and what left the counting short:
candidates not counted in time (`uncounted`, `partial`) and the lines search adds while
the index is incomplete (`notes`). `note` turns it into the short text a session reads,
opening with the reminder's sentence, or, for a session that gets no reminder, with
`HEADING_ALONE`.

The prompt is cut with the index tokenizer's Unicode rule. Short punctuation joins keep
technical names and paths in one unit; other punctuation ends a clause. English function
words from the packaged glue list keep prose out of the candidate runs.

Each distinct candidate is probed against the full-text table before session rows are
read. Session counts then run from the fewest matching rows to the most, phrases before
words on a tie. The scans stream newest row ids first and stop at the word or phrase cap.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from . import index, search, settings, state
from .index import StateUnreadable

#: The most prompt tokens weighed.
MAX_TOKENS = 120
#: The most matching rows a candidate probe reads.
ROW_PROBE = 2000
#: A word at this many sessions is common rather than history.
WORD_COMMON = 50
#: A phrase at this many sessions is common rather than history.
PHRASE_COMMON = 200
#: The most parts with history kept for the note.
PARTS_SHOWN = 5
#: The most new units kept for the note.
NEW_SHOWN = 4
#: The most closest sessions kept for the note.
CLOSEST_SHOWN = 2
#: Punctuation that can join two tokens into one technical unit.
JOIN = frozenset("-_./:@#~\\")
#: The session table's alias on the index reader.
STATE = search.STATE


@dataclass(frozen=True, kw_only=True)
class Token:
    """One prompt token and the separator immediately before it."""

    text: str
    before: str


@dataclass(frozen=True, kw_only=True)
class Unit:
    """One searchable unit, with whether it starts a clause."""

    tokens: tuple[str, ...]
    text: str
    clause: bool


@dataclass(frozen=True, kw_only=True)
class Candidate:
    """A content unit or a run of two or three adjacent content units."""

    start: int
    unit_count: int
    tokens: tuple[str, ...]
    text: str
    order: int

    @property
    def key(self) -> tuple[str, ...]:
        """The candidate's case-folded words, used to share one count."""
        return tuple(token.casefold() for token in self.tokens)

    @property
    def is_word(self) -> bool:
        """Whether this is one unit made from one token."""
        return self.unit_count == 1 and len(self.tokens) == 1

    @property
    def common_at(self) -> int:
        """The session count at which this candidate is common."""
        return WORD_COMMON if self.is_word else PHRASE_COMMON


@dataclass(frozen=True, kw_only=True)
class SessionMatch:
    """One matching session and its newest scanned matching row."""

    harness: str
    session_id: str
    at: float


@dataclass(frozen=True, kw_only=True)
class Count:
    """The sessions counted for one distinct candidate."""

    sessions: tuple[SessionMatch, ...]


@dataclass(frozen=True, kw_only=True)
class PickedPart:
    """A selected candidate and its count."""

    candidate: Candidate
    count: Count


@dataclass(frozen=True, kw_only=True)
class PickedNew:
    """A selected new unit and its zero-or-one session count."""

    candidate: Candidate
    sessions: int


@dataclass(frozen=True, kw_only=True)
class PickedClosest:
    """A closest matching session before presentation fields are added."""

    session: SessionMatch
    score: float


@dataclass(frozen=True, kw_only=True)
class Counted:
    """The internal result of cutting, counting and choosing prompt parts."""

    parts: tuple[PickedPart, ...]
    new: tuple[PickedNew, ...]
    common: int
    closest: tuple[PickedClosest, ...]
    tokens: int
    uncounted: int
    partial: bool
    elapsed_ms: int
    filling: search.Filling | None
    rebuilding: float | None
    unread: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Part:
    """A part with history: its text as the prompt wrote it, how many past sessions hold
    it, and the newest time among their scanned matching rows (seconds since the epoch;
    None when no row had one)."""

    text: str
    sessions: int
    last_at: float | None


@dataclass(frozen=True, kw_only=True)
class NewUnit:
    """A unit held by no past session (`sessions` 0) or by one (1)."""

    text: str
    sessions: int


@dataclass(frozen=True, kw_only=True)
class Closest:
    """A past session worth opening: its id and harness, `around` the newest time of its
    rows holding a scoring part (seconds since the epoch; None when none had one), and
    the `moxi sessions read` command that opens it there."""

    session_id: str
    harness: str
    around: float | None
    read_command: str


@dataclass(frozen=True, kw_only=True)
class Weighing:
    """What `weigh` found. `parts` and `new` are in prompt order. `common` counts the
    parts at `common_at_least` sessions or more (a phrase's own cap is higher, so every
    common part came up in at least that many). `uncounted` is how many candidates
    weren't counted for lack of time, and `partial` says whether any was. `notes` holds
    one line for each state that leaves the index incomplete. `weighed_tokens` is how
    many of the prompt's tokens were weighed."""

    parts: list[Part]
    new: list[NewUnit]
    common: int
    common_at_least: int
    uncounted: int
    partial: bool
    closest: tuple[Closest, ...]
    weighed_tokens: int
    elapsed_ms: int
    notes: tuple[str, ...]


class _Clock:
    """One optional deadline shared by every index statement."""

    def __init__(self, timeout_s: float | None):
        self.started = time.monotonic()
        self.deadline = None if timeout_s is None else self.started + max(0.0, timeout_s)

    def left(self) -> float | None:
        """Seconds left, or None when this weighing has no deadline."""
        if self.deadline is None:
            return None
        return max(0.0, self.deadline - time.monotonic())

    def elapsed_ms(self) -> int:
        """Elapsed whole milliseconds."""
        return round((time.monotonic() - self.started) * 1000)


def cut(text: str) -> tuple[Token, ...]:
    """The first `MAX_TOKENS` tokens of `text`, preserving each separator before it."""
    if not isinstance(text, str):
        return ()
    found: list[Token] = []
    word: list[str] = []
    separator: list[str] = []

    def end() -> bool:
        if not word:
            return False
        found.append(Token(text="".join(word)[:search.MAX_TOKEN_CHARS],
                           before="".join(separator)))
        word.clear()
        separator.clear()
        return len(found) >= MAX_TOKENS

    for ch in text:
        if search.token_char(ch):
            word.append(ch)
        else:
            if end():
                break
            separator.append(ch)
    if len(found) < MAX_TOKENS:
        end()
    return tuple(found[:MAX_TOKENS])


def units(tokens: tuple[Token, ...]) -> tuple[Unit, ...]:
    """Join short technical separators and mark every non-space separator as a clause."""
    found: list[Unit] = []
    for position, token in enumerate(tokens):
        joined = (position > 0 and 1 <= len(token.before) <= 2
                  and all(ch in JOIN for ch in token.before))
        if joined and found:
            before = found[-1]
            found[-1] = Unit(tokens=before.tokens + (token.text,),
                             text=before.text + token.before + token.text,
                             clause=before.clause)
            continue
        prefix = ""
        separator = token.before
        for size in (2, 1):
            suffix = token.before[-size:]
            if len(suffix) == size and all(ch in JOIN for ch in suffix):
                prefix = suffix
                separator = token.before[:-size]
                break
        clause = position == 0 or any(ch != " " for ch in separator)
        found.append(Unit(tokens=(token.text,), text=prefix + token.text, clause=clause))
    return tuple(found)


def load_glue(path: Path | None = None) -> frozenset[str]:
    """Read the packaged glue words, or the UTF-8 replacement at `path`."""
    try:
        if path is None:
            text = resources.files(__package__).joinpath("glue-en.txt").read_text(
                encoding="utf-8")
        else:
            text = path.read_text(encoding="utf-8")
    except UnicodeError as exc:
        name = "glue-en.txt" if path is None else str(path)
        raise OSError(f"{name}: {exc}") from None
    return frozenset(line.strip().casefold() for line in text.splitlines()
                     if line.strip() and not line.lstrip().startswith("#"))


def is_glue(unit: Unit, glue: frozenset[str]) -> bool:
    """Whether every token of `unit` is glue, one character, or all digits."""
    return all(token.casefold() in glue or len(token) == 1 or token.isdigit()
               for token in unit.tokens)


def candidates(found: tuple[Unit, ...], glue: frozenset[str]) -> tuple[Candidate, ...]:
    """Every content unit and two- or three-unit content run inside one clause."""
    out: list[Candidate] = []
    order = 0
    for start, unit in enumerate(found):
        if is_glue(unit, glue):
            continue
        out.append(Candidate(start=start, unit_count=1, tokens=unit.tokens,
                             text=unit.text, order=order))
        order += 1
        for unit_count in (2, 3):
            end = start + unit_count - 1
            if end >= len(found) or found[end].clause or is_glue(found[end], glue):
                break
            words = tuple(word for item in found[start:end + 1] for word in item.tokens)
            display = " ".join(item.text for item in found[start:end + 1])
            out.append(Candidate(start=start, unit_count=unit_count, tokens=words,
                                 text=display, order=order))
            order += 1
    return tuple(out)


def _phrase(tokens: tuple[str, ...]) -> str:
    return '"' + " ".join(token.replace('"', '""') for token in tokens) + '"'


def _inside(part: Candidate, whole: Candidate) -> bool:
    return (part is not whole and part.start >= whole.start
            and part.start + part.unit_count <= whole.start + whole.unit_count)


def _run(conn, clock: _Clock, call):
    """Run one database call inside the weighing's remaining deadline."""
    left = clock.left()
    if left is None:
        return call()
    if left <= 0:
        raise state.Late("weighing deadline reached")
    with state.bounded(conn, left):
        return call()


def _probe(conn, candidate: Candidate) -> int:
    return int(conn.execute(
        "SELECT count(*) FROM (SELECT rowid FROM rows_fts "
        "WHERE rows_fts MATCH ? LIMIT ?)",
        (_phrase(candidate.tokens), ROW_PROBE)).fetchone()[0])


def _session_count(conn, candidate: Candidate, filters, session_id: str | None) -> Count:
    where = filters.where()
    params = [_phrase(candidate.tokens), *filters.params]
    if session_id is not None:
        where += " AND r.session_id != ?"
        params.append(session_id)
    cursor = conn.execute(
        "SELECT r.harness, r.session_id, r.time FROM rows_fts "
        "JOIN rows AS r ON r.id = rows_fts.rowid "
        f"WHERE rows_fts MATCH ? AND {where} ORDER BY rows_fts.rowid DESC",
        params)
    seen: dict[tuple[str, str], SessionMatch] = {}
    try:
        for harness, found_session, at in cursor:
            key = (str(harness), str(found_session))
            when = 0.0 if at is None else float(at)
            if key in seen:
                if when > seen[key].at:
                    seen[key] = SessionMatch(harness=key[0], session_id=key[1], at=when)
                continue
            if len(seen) >= candidate.common_at:
                break
            seen[key] = SessionMatch(harness=key[0], session_id=key[1], at=when)
    finally:
        cursor.close()
    return Count(sessions=tuple(seen.values()))


def _pick(all_candidates: tuple[Candidate, ...], counts: Mapping[tuple[str, ...], Count],
          total_sessions: int) -> tuple[tuple[PickedPart, ...], tuple[PickedNew, ...],
                                         int, tuple[PickedClosest, ...]]:
    used: set[int] = set()
    done: set[tuple[str, ...]] = set()
    history: list[PickedPart] = []
    new: list[PickedNew] = []
    common = 0
    ordered = sorted((candidate for candidate in all_candidates
                      if candidate.key in counts),
                     key=lambda candidate: (-candidate.unit_count, candidate.order))
    for candidate in ordered:
        span = set(range(candidate.start, candidate.start + candidate.unit_count))
        if span & used:
            continue
        if candidate.key in done:
            used.update(span)
            continue
        done.add(candidate.key)
        count = counts[candidate.key]
        sessions = len(count.sessions)
        if sessions >= candidate.common_at:
            common += 1
            used.update(span)
        elif sessions >= 2:
            history.append(PickedPart(candidate=candidate, count=count))
            used.update(span)
        elif candidate.unit_count == 1:
            new.append(PickedNew(candidate=candidate, sessions=sessions))
            used.update(span)

    kept = sorted(history,
                  key=lambda item: (item.candidate.is_word, len(item.count.sessions),
                                    item.candidate.order))[:PARTS_SHOWN]
    kept.sort(key=lambda item: item.candidate.order)
    kept_new = tuple(sorted(new, key=lambda item: item.candidate.order)[:NEW_SHOWN])
    phrases = [item for item in kept if not item.candidate.is_word]
    scorers = phrases or kept
    scores: dict[tuple[str, str], tuple[float, SessionMatch]] = {}
    for item in scorers:
        weight = math.log(1 + max(1, total_sessions) / len(item.count.sessions))
        for matched in item.count.sessions:
            key = (matched.harness, matched.session_id)
            score, newest = scores.get(key, (0.0, matched))
            if matched.at > newest.at:
                newest = matched
            scores[key] = (score + weight, newest)
    closest = tuple(PickedClosest(session=matched, score=score_value)
                    for _, (score_value, matched) in sorted(
                        scores.items(), key=lambda item: (-item[1][0], -item[1][1].at,
                                                         item[0]))[:CLOSEST_SHOWN])
    return tuple(kept), kept_new, common, closest


def count(text: str, *, glue: frozenset[str], project: str | None = None,
          session_id: str | None = None, scratch: bool = False, forks: bool = False,
          subagents: bool = False, timeout_s: float | None = None,
          env: Mapping[str, str] | None = None) -> Counted:
    """Cut, count and choose prompt parts. Presentation is added by `weigh` and `note`.

    With `timeout_s`, the lock wait and every statement share one deadline; running out
    stops the counting and keeps what was counted, `partial` true. A prompt with no
    candidate opens no index.
    """
    import sqlite3

    clock = _Clock(timeout_s)
    prompt_tokens = cut(text)
    all_candidates = candidates(units(prompt_tokens), glue)
    counts: dict[tuple[str, ...], Count] = {}
    probes: dict[tuple[str, ...], int] = {}
    scheduled: set[tuple[str, ...]] = {candidate.key for candidate in all_candidates}
    finished: set[tuple[str, ...]] = set()
    filling = None
    unread: tuple[str, ...] = ()
    total_sessions = 1
    rebuild_at = None
    if all_candidates:
        rebuild_at = search.rebuilding(env)
        try:
            reader = _open(clock, env)
        except state.Late:
            reader = None
        if reader is not None:
            with reader:
                conn = reader.conn
                try:
                    filling, unread, total_sessions, filters = _setup(
                        reader, clock, env, project=project, scratch=scratch,
                        forks=forks, subagents=subagents)
                    _count_all(conn, clock, all_candidates, filters, session_id,
                               counts=counts, probes=probes, scheduled=scheduled,
                               finished=finished)
                except state.Late:
                    pass
                except sqlite3.DatabaseError as exc:
                    raise index.IndexUnreadable(f"{reader.path}: {exc}") from None
    left_over = len(scheduled - finished)
    parts, new, common, closest = _pick(all_candidates, counts, total_sessions)
    return Counted(parts=parts, new=new, common=common, closest=closest,
                   tokens=len(prompt_tokens), uncounted=left_over,
                   partial=left_over > 0, elapsed_ms=clock.elapsed_ms(), filling=filling,
                   rebuilding=rebuild_at, unread=unread)


def _open(clock: _Clock, env: Mapping[str, str] | None) -> index.Reader:
    """The current generation, its lock waited for no longer than the time left.

    Under a deadline, a lock still held when the time is up raises `Late`, as a slow
    statement does; an index that can't be read raises at once, as search's does.
    """
    left = clock.left()
    try:
        return index.open_read(env, lock_wait=index.READ_LOCK_WAIT if left is None
                               else left)
    except index.IndexUnreadable:
        if clock.left() == 0.0:
            raise state.Late("weighing deadline reached waiting for the index") from None
        raise


def _setup(reader: index.Reader, clock: _Clock, env: Mapping[str, str] | None, *,
           project: str | None, scratch: bool, forks: bool, subagents: bool):
    """What the index says of itself, the session total, and the search scope."""
    import sqlite3

    from . import roots

    conn = reader.conn
    try:
        with_state = _run(conn, clock, lambda: reader.attach_state(STATE)
                          and search._has_sessions(conn))  # noqa: SLF001 -- search's own test
    except sqlite3.DatabaseError as exc:
        raise StateUnreadable(f"{state.path(env)}: {exc}") from None
    filling = _run(conn, clock, lambda: search.filling(conn))
    unread = tuple(_run(conn, clock, lambda: roots.not_read_yet(roots.read_all(conn))))
    if with_state:
        sql = f"SELECT count(*) FROM {STATE}.sessions"
    else:
        sql = "SELECT count(*) FROM (SELECT 1 FROM rows GROUP BY harness, session_id)"
    total_sessions = int(_run(conn, clock, lambda: conn.execute(sql).fetchone()[0]))
    filters = search._Filters(  # noqa: SLF001 -- memory's shared search scope
        "r", project=project, since=None, harness=None, subagents=subagents,
        scratch=scratch, forks=forks, with_state=with_state, has_agent=True)
    return filling, unread, total_sessions, filters


def _count_all(conn, clock: _Clock, all_candidates: tuple[Candidate, ...], filters,
               session_id: str | None, *, counts: dict[tuple[str, ...], Count],
               probes: dict[tuple[str, ...], int], scheduled: set[tuple[str, ...]],
               finished: set[tuple[str, ...]]) -> None:
    """Probe rows, then count sessions fewest probed rows first, filling `counts`.

    A candidate skipped because it can't have history leaves `scheduled`; one counted
    joins `finished`. `Late` leaves both as they stand.
    """
    words = [candidate for candidate in all_candidates if candidate.is_word]
    phrases = [candidate for candidate in all_candidates if not candidate.is_word]
    for candidate in words:
        if candidate.key not in probes:
            probes[candidate.key] = _run(
                conn, clock, lambda candidate=candidate: _probe(conn, candidate))
    for candidate in phrases:
        if any(probes.get(part.key) == 0 for part in words if _inside(part, candidate)):
            scheduled.discard(candidate.key)
            continue
        if candidate.key not in probes:
            probes[candidate.key] = _run(
                conn, clock, lambda candidate=candidate: _probe(conn, candidate))

    distinct: dict[tuple[str, ...], Candidate] = {}
    for candidate in all_candidates:
        distinct.setdefault(candidate.key, candidate)
    order = sorted((candidate for key, candidate in distinct.items() if key in scheduled),
                   key=lambda candidate: (probes[candidate.key], candidate.is_word,
                                          candidate.order))
    for candidate in order:
        if any(part.key in counts and len(counts[part.key].sessions) < 2
               for part in all_candidates if _inside(part, candidate)):
            scheduled.discard(candidate.key)
            continue
        if probes[candidate.key] == 0:
            counts[candidate.key] = Count(sessions=())
        else:
            counts[candidate.key] = _run(
                conn, clock, lambda candidate=candidate: _session_count(
                    conn, candidate, filters, session_id))
        finished.add(candidate.key)


def weigh(text: str, *, project: str | None = None, session_id: str | None = None,
          scratch: bool = False, forks: bool = False, subagents: bool = False,
          timeout_s: float | None = None, env: Mapping[str, str] | None = None) -> Weighing:
    """Weigh `text` against the past sessions search would search.

    `project` counts only that project label's sessions; `session_id`'s rows never
    count. `scratch`, `forks` and `subagents` count those sessions or rows too, as they
    do on `search`. With `timeout_s`, running out stops the counting and returns what
    was counted, `partial` true: `weigh` never raises `Late`. A missing or unreadable
    index or state store raises search's exceptions.
    """
    from .cli import incomplete, read_line

    glue_path = settings.read(env)["weigh.glue"]
    counted = count(text, glue=load_glue(glue_path), project=project, session_id=session_id,
                    scratch=scratch, forks=forks, subagents=subagents,
                    timeout_s=timeout_s, env=env)
    parts = [Part(text=item.candidate.text, sessions=len(item.count.sessions),
                  last_at=_newest(item.count.sessions))
             for item in counted.parts]
    new = [NewUnit(text=item.candidate.text, sessions=item.sessions)
           for item in counted.new]
    closest = []
    for item in counted.closest:
        matched = item.session
        around = matched.at or None
        closest.append(Closest(
            session_id=matched.session_id, harness=matched.harness, around=around,
            read_command=read_line(_Seen(matched.harness, matched.session_id, around))))
    return Weighing(parts=parts, new=new, common=counted.common,
                    common_at_least=WORD_COMMON, uncounted=counted.uncounted,
                    partial=counted.partial, closest=tuple(closest),
                    weighed_tokens=counted.tokens, elapsed_ms=counted.elapsed_ms,
                    notes=tuple(incomplete(counted)))


@dataclass(frozen=True)
class _Seen:
    """What `cli.read_line` reads of a hit."""

    harness: str
    session_id: str
    time: float | None


def _newest(sessions: tuple[SessionMatch, ...]) -> float | None:
    return max((matched.at for matched in sessions), default=0.0) or None


#: What the note's heading says of its counts.
_COUNTS = "(sessions, last time; a count, not a decision):"
#: What the note says before its lines, after the reminder's sentence.
HEADING = f"Parts of this prompt they mention {_COUNTS}"
#: The note's first line where it doesn't open with the reminder's sentence.
HEADING_ALONE = f"memory: parts of this prompt that past sessions mention {_COUNTS}"
#: The most characters of a part's text the note shows.
TEXT_CHARS = 40


def note(weighing: Weighing, *, opens_with_reminder: bool = True) -> str | None:
    """The note for `weighing`: a heading opening with the reminder's sentence, then a
    line each for the parts with history, the new units, the common and uncounted parts,
    and the closest sessions, each only when it has something. None when there was
    nothing to weigh. With `opens_with_reminder` false the heading is `HEADING_ALONE`,
    for a session that gets no reminder; the lines under it are the same."""
    from .clock import day
    from .listener import REMINDER

    if not (weighing.parts or weighing.new or weighing.common or weighing.uncounted):
        return None
    lines = [f"{REMINDER} {HEADING}" if opens_with_reminder else HEADING_ALONE]
    if weighing.parts:
        lines.append("  " + "; ".join(
            f"{_quote(part.text)} {part.sessions}"
            + ("" if part.last_at is None else f", last {day(part.last_at)}")
            for part in weighing.parts))
    complete = not weighing.notes
    if complete and weighing.new:
        groups = []
        for sessions, words in ((0, "in no past session"), (1, "in one")):
            shown = [_quote(unit.text) for unit in weighing.new if unit.sessions == sessions]
            if shown:
                groups.append(f"{words}: {', '.join(shown)}")
        lines.append("  new: " + "; ".join(groups))
    rest = []
    if weighing.common:
        other = " other" if weighing.parts else ""
        noun = "part" if weighing.common == 1 else "parts"
        each = "" if weighing.common == 1 else " each"
        rest.append(f"common: {weighing.common}{other} {noun} came up in "
                    f"{weighing.common_at_least} or more sessions{each}")
    if weighing.uncounted:
        rest.append(f"not counted in time: {weighing.uncounted}")
    if not complete:
        rest.append("index incomplete, so no part is called new")
    if rest:
        lines.append("  " + "; ".join(rest))
    if weighing.closest:
        lines.append("  closest past sessions: "
                     + "; ".join(item.read_command for item in weighing.closest))
    return "\n".join(lines)


def _quote(text: str) -> str:
    if len(text) > TEXT_CHARS:
        text = text[:TEXT_CHARS - 1] + "…"
    return f'"{text}"'


__all__ = [
    # keep-sorted start
    "CLOSEST_SHOWN",
    "Candidate",
    "Closest",
    "Counted",
    "HEADING",
    "HEADING_ALONE",
    "JOIN",
    "MAX_TOKENS",
    "NEW_SHOWN",
    "NewUnit",
    "PARTS_SHOWN",
    "PHRASE_COMMON",
    "Part",
    "ROW_PROBE",
    "TEXT_CHARS",
    "Token",
    "Unit",
    "WORD_COMMON",
    "Weighing",
    "candidates",
    "count",
    "cut",
    "is_glue",
    "load_glue",
    "note",
    "units",
    "weigh",
    # keep-sorted end
]
