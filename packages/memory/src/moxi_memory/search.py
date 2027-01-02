"""Searching the index: the query, the filters, the ranking, and what a search can see.

**The query.** A query is cut into tokens the way the index's tokenizer cuts text
(`cut`): letters, digits and marks make up a token, and everything else (spaces,
punctuation, symbols, control characters) separates two. Each token is quoted, so no
character an agent types can reach FTS5's query syntax. FTS5 stems each quoted token the
way it stemmed the text, so `running` finds `runs`. Phrase, prefix and NEAR queries are
not offered.

**Every word first, topped up.** A query of two tokens or more looks first for rows that
hold every token (`match_every`). When those are fewer than the limit, the list is filled
to the limit with the rows that hold any token (`match`), in that search's own order,
leaving out any already shown, and the result says it widened. A one-token query is one
search.

**The ranking.** Each part is ranked by BM25, best first; a tie goes to the newer row,
then to the lower row id. The rows with every token come before the rows added to fill
the list.

**What is searched.** Tier 1 (`rows`: main-session messages and tool calls) always; tier 2
(`tails`: the end of each tool result) only with `results`; subagent rows only with
`subagents` (they exist only when config `index.include_subagents` is on). A session whose launch
kind is `scratch` is left out of every tier unless `scratch` is asked, and one whose kind
is `fork` (a launch that copied another session's transcript) or `child` (a child
preset's launch, such as a chat recall, which recalls from the others) unless `forks` is
asked.
The kind is read from the session table, attached read-only beside the index, so a kind learned after the
rows were written applies at the next search with no rewrite of the index.

**The project.** A session's project is the session table's label; a row's own label
counts only where that table gives none, for a session it doesn't know or holds without
a label. A `project` filter and each hit's `project` go by that one rule, so a session
whose label changed after some of its rows were read is found whole under its new one.

**How it runs.** Each filter is a set of row ids that one of the index's indexes, or the
session table, answers without reading a row; the full-text table ranks the matches
inside those sets, and only the rows it takes are read. An index without `rows_by_agent`
(schema 4) or without the session table runs the one statement of earlier versions,
which goes by the row's own label. Every statement of a search reads one snapshot of the
index, in one read transaction.

**What a search can see that leaves its answer incomplete**, and returns beside the hits:
`filling`, while the first full read hasn't finished, and `rebuilding`, the start time of
a rebuild that is running (the search reads the generation from before it). A missing
or unreadable index raises `IndexMissing` or `IndexUnreadable`, and a state store that can't
be read raises `StateUnreadable`, a kind of `IndexUnreadable` that names the store; none
is ever an empty answer.

A search only reads. It holds the shared lock of the generation it opened until it ends,
so a rebuild that switches meanwhile leaves that generation for it to read to the end,
and it never takes the writer lock, even for a moment.
"""

from __future__ import annotations

import dataclasses
import time
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from . import index
from .index import IndexMissing, IndexUnreadable, StateUnreadable
from .roots import CLOUD
from .table import CHILD, FORK, SCRATCH

#: The most tokens a query keeps; the rest are dropped.
MAX_TOKENS = 64
#: The most characters one token keeps.
MAX_TOKEN_CHARS = 100
#: How many tokens a snippet holds at most.
SNIPPET_TOKENS = 16
#: The marks around a matched token in a snippet, and what stands for cut text.
SNIPPET_OPEN = "«"
SNIPPET_CLOSE = "»"
SNIPPET_CUT = "…"
#: The session table's alias on a reader's connection.
STATE = "st"
#: The kind a tier 2 hit shows: the end of a tool result.
RESULT = "result"
#: The Unicode categories that separate tokens besides separators (spaces), punctuation
#: and symbols: control, format and surrogate characters. Everything else (letters,
#: digits, marks, private use) is part of a token, as in the index's tokenizer.
_SEPARATES = ("Cc", "Cf", "Cs")


@dataclass(frozen=True)
class Hit:
    """One hit.

    `tier` is 1 (a main-session message or tool call), 2 (the end of a tool result) or
    `subagent` (a subagent's message or tool call). `session_id` is always the main
    session's id; `agent_id` is the subagent's own id on a subagent hit, else None.
    `kind` is the row's kind: `user`, `assistant`, `tool`, or `result` for tier 2.
    `failed` says whether the tool failed, on a tier 2 hit (else None). `time` is
    seconds since the epoch, or None when the record had none. `snippet` is the matched
    part of the text, redacted as stored, with each match marked. `score` is BM25's
    (lower is better). `writer` is the row's writer as stored (`person`, `model`, a
    delivered message's `hook`, `channel`, `peer`, `coordinator` or `task`, and so on),
    or None for a tier 2 hit and a row stored with none. `every_word` says whether the
    row holds every token of the query; False only on a hit added to fill the list.
    `held_in` is the kind of root the row's session was read from (`live`, `cowork`,
    `cloud`, `uploaded`, `archive`); `is_cloud` says it was sessions' store of pulled
    cloud copies.
    """

    harness: str
    session_id: str
    agent_id: str | None
    time: float | None
    project: str | None
    kind: str
    tier: int | str
    snippet: str
    key: str
    score: float
    failed: bool | None = None
    writer: str | None = None
    every_word: bool = True
    held_in: str = "live"

    @property
    def is_cloud(self) -> bool:
        return self.held_in == CLOUD


@dataclass(frozen=True)
class Filling:
    """Progress of an unfinished first read, with the live roots it couldn't list."""

    read: int
    listed: int | None
    blocked: tuple[str, ...] = ()
    has_retained: bool = False
    restarting: bool = False

    def detail(self) -> str:
        if self.blocked:
            noun = "folder" if len(self.blocked) == 1 else "folders"
            return f"couldn't list the {noun} {', '.join(self.blocked)}"
        if self.listed is not None:
            return f"{self.read} of {self.listed} so far"
        return ""


@dataclass(frozen=True)
class OldSessions:
    """The current switch and cutoff, independently of which rows the index holds."""

    is_on: bool | None = True
    before: float | None = None
    imported_from: str | None = None

    def to_json(self, fill: Filling | None) -> dict[str, object]:
        state = "off" if self.is_on is False else "reading" if fill is not None else "read"
        return {"state": state, "before": self.before}

    def progress_note(self, fill: Filling | None) -> str | None:
        if fill is None:
            return None
        if fill.restarting:
            return ("Memory still needs to read the past sessions that were left out. "
                    "Some may be missing.")
        if self.is_on is False:
            subject = "your newer sessions"
        elif self.is_on is None:
            subject = "your sessions"
        else:
            subject = "your past sessions"
        detail = fill.detail()
        if detail and (fill.blocked or self.is_on is not False):
            subject += f" ({detail})"
        if not detail and fill.read == 0 and not fill.has_retained and self.is_on is not False:
            return f"Memory hasn't read {subject} yet, so some may be missing."
        return f"Memory hasn't finished reading {subject}, so some may be missing."

    def exclusion_note(self, *, offer_enable: bool) -> str | None:
        if self.is_on is not False or self.imported_from is not None:
            return None
        from .clock import show
        from .old_sessions import ENABLE_LINE

        text = ("Old sessions are off." if self.before is None else
                f"Sessions from before {show(self.before)} are left out of new reads.")
        if offer_enable and self.before is not None:
            return f"{text} To read them, run {ENABLE_LINE}."
        return text


@dataclass(frozen=True)
class Result:
    """A search's answer.

    `hits`, best first. `rows`: how many rows the search looked through, after its
    filters, or None when the search wasn't asked to count them. `tokens`: the query as
    searched. `filling`: a `Filling` while the first full read hasn't finished, else
    None. `rebuilding`: the start time of a rebuild that is
    running (seconds since the epoch; 0.0 when it hasn't written its time yet), else
    None. `generation`: the index generation read. `unread`: the archive folders sessions'
    config named at the last walk that no run they answered has listed whole, whose
    sessions are not in these results. `widened`: whether hits holding only some of the
    query's tokens were added after those holding every token; False when none was.

    `partial`: the search's `timeout_s` ran out before it had read everything. A pass
    (every word, then any word, each over `rows` and then `tails`) counts once its rows
    were ranked and read; an unfinished one adds nothing. What the time cut off is
    empty: `hits` holds the finished passes' hits, `widened` is False unless such a
    pass added one, `rows` is None (also when it was asked for), `generation` is None
    when the index wasn't open yet, `filling` None and `unread` empty when they weren't
    read. `tokens`, `rebuilding` and `old_sessions` are read before the index is opened
    and are always set. A search without `timeout_s` is never partial.
    """

    hits: tuple[Hit, ...]
    rows: int | None
    tokens: tuple[str, ...]
    filling: Filling | None
    rebuilding: float | None
    generation: int | None
    unread: tuple[str, ...] = ()
    widened: bool = False
    old_sessions: OldSessions = OldSessions()
    partial: bool = False


# -- the query ------------------------------------------------------------------------

def token_char(ch: str) -> bool:
    """Whether `ch` is part of a token under the index tokenizer's Unicode rule."""
    category = unicodedata.category(ch)
    return not (category[0] in "ZPS" or category in _SEPARATES)


def cut(query: str) -> tuple[str, ...]:
    """The query's tokens, as the tokenizer cuts text: in order, each kept once (case
    folded), at most `MAX_TOKENS` of them, each at most `MAX_TOKEN_CHARS` long."""
    if not isinstance(query, str):
        return ()
    tokens: list[str] = []
    seen: set[str] = set()
    word: list[str] = []

    def end() -> None:
        if word:
            token = "".join(word)[:MAX_TOKEN_CHARS]
            folded = token.casefold()
            if folded not in seen:
                seen.add(folded)
                tokens.append(token)
            word.clear()

    for ch in query:
        if token_char(ch):
            word.append(ch)
        else:
            end()
        if len(tokens) >= MAX_TOKENS:
            break
    end()
    return tuple(tokens[:MAX_TOKENS])


def _quoted(tokens: tuple[str, ...]) -> list[str]:
    return ['"' + t.replace('"', '""') + '"' for t in tokens]


def match(tokens: tuple[str, ...]) -> str:
    """The FTS5 query for `tokens`: each quoted (a quote inside doubled), OR-joined."""
    return " OR ".join(_quoted(tokens))


def match_every(tokens: tuple[str, ...]) -> str:
    """The FTS5 query holding every token: each quoted, joined by FTS5's implicit AND."""
    return " ".join(_quoted(tokens))


def since_seconds(since: float | int | datetime | None) -> float | None:
    """`since` as seconds since the epoch: a number as given, a datetime with no zone
    read in the time setting's zone (`moxi.times.read_local`)."""
    if since is None:
        return None
    if isinstance(since, datetime):
        if since.tzinfo is not None:
            return since.timestamp()
        from moxi import times

        return times.read_local(since.isoformat())
    if isinstance(since, bool) or not isinstance(since, (int, float)):
        raise TypeError(f"since is {since!r}: give seconds since the epoch or a datetime")
    return float(since)


# -- the search -----------------------------------------------------------------------

class _Filters:
    """The WHERE clauses and parameters shared by the hit query and the count."""

    def __init__(self, alias: str, *, project, since, harness, subagents, scratch,
                 with_state: bool, has_agent: bool, forks: bool = False):
        self.alias = alias
        self.clauses: list[str] = []
        self.params: list[object] = []
        if project is not None:
            self.clauses.append(f"{alias}.label = ?")
            self.params.append(project)
        if harness is not None:
            self.clauses.append(f"{alias}.harness = ?")
            self.params.append(harness)
        if since is not None:
            self.clauses.append(f"{alias}.time >= ?")
            self.params.append(since)
        if has_agent and not subagents:
            self.clauses.append(f"{alias}.agent_id IS NULL")
        #: The launch kinds whose sessions this search leaves out.
        self.kinds_out: tuple[str, ...] = () if not with_state else tuple(
            kind for kind, asked in ((SCRATCH, scratch), (FORK, forks), (CHILD, forks))
            if not asked)

    def _kinds(self) -> str:
        return ", ".join(f"'{kind}'" for kind in self.kinds_out)

    def where(self, *, kinds: bool = True) -> str:
        clauses = list(self.clauses)
        if kinds and self.kinds_out:
            clauses.append(
                f"NOT EXISTS (SELECT 1 FROM {STATE}.sessions AS s WHERE "
                f"s.harness = {self.alias}.harness AND s.session_id = {self.alias}.session_id "
                f"AND s.kind IN ({self._kinds()}))")
        return " AND ".join(clauses) if clauses else "1"


def _hits(conn, table: str, expr: str, filters: _Filters, limit: int, *,
          every_word: bool) -> list[tuple]:
    """Today's statement: the best `limit` matches of `expr` in `table` that `filters`
    let through, each row read and checked against them. Run for an index without the
    sets' indexes or without the session table; its project is the row's own label."""
    fts = f"{table}_fts"
    held = "coalesce(r.held_in, 'live')" if index.has_held_in(conn) else "'live'"
    if table == "rows":
        wrote = "r.writer" if index.has_writer(conn) else "NULL"
        extra = f"r.agent_id, r.kind, NULL, {wrote}, {held}"
    else:
        extra = f"NULL, '{RESULT}', r.failed, NULL, {held}"
    sql = (f"SELECT r.id, r.harness, r.session_id, r.label, r.time, r.key, {extra}, "
           f"snippet({fts}, 0, ?, ?, ?, ?), bm25({fts}) AS score "
           f"FROM {fts} JOIN {table} AS r ON r.id = {fts}.rowid "
           f"WHERE {fts} MATCH ? AND {filters.where()} "
           f"ORDER BY score, r.time DESC, r.id LIMIT ?")
    params = [SNIPPET_OPEN, SNIPPET_CLOSE, SNIPPET_CUT, SNIPPET_TOKENS, expr,
              *filters.params, limit]
    return [_found(table, (*row[:11], row[12]), row[11], every_word=every_word)
            for row in conn.execute(sql, params)]


def _found(table: str, facts: tuple, snippet: str | None, *, every_word: bool) -> tuple:
    """One hit as `_best` orders it: score, newest first, `rows` before `tails`, row id,
    then the `Hit`. `facts` is the row's id, harness, session id, project, time, key,
    agent id, kind, failed, writer, held_in, then its score."""
    rid, harness, sid, label, at, key, agent, kind, failed, wrote, held_in, score = facts
    tier: int | str = 2 if table == "tails" else ("subagent" if agent else 1)
    return (score, -(at if at is not None else float("-inf")),
            0 if table == "rows" else 1, rid,
            Hit(harness=harness, session_id=sid, agent_id=agent, time=at,
                project=label, kind=kind, tier=tier,
                snippet=" ".join(str(snippet or "").split()), key=key,
                score=float(score),
                failed=None if failed is None else bool(failed),
                writer=wrote, every_word=every_word,
                held_in=str(held_in or "live")))


# -- the sets ---------------------------------------------------------------------------

#: How many matches the ranking takes at first, at least: this, or twice the limit.
TAKE = 200
#: How many row ids one statement names at most when it reads rows by id.
READ_CHUNK = 500


def _materialized() -> str:
    """`MATERIALIZED` where SQLite knows the word (3.35 on), else nothing."""
    import sqlite3

    return "MATERIALIZED " if sqlite3.sqlite_version_info >= (3, 35, 0) else ""


def sets_usable(conn, *, with_state: bool) -> bool:
    """Whether the filters can be answered as sets of row ids: the index has
    `rows_by_agent` (schema 4 on) and the session table is attached."""
    return with_state and conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'rows_by_agent'"
    ).fetchone() is not None


class _Sets:
    """The filters of one table as sets of row ids, each answered from one of the
    table's indexes or the session table without reading a row, and the project rule:
    a session's project is the session table's label, and a row's own label only where
    that table gives none."""

    def __init__(self, table: str, *, project, since, harness, subagents, kinds_out):
        self.table = table
        self.project = project
        self.since = since
        self.harness = harness
        self.agents_out = table == "rows" and not subagents
        self.kinds_out = tuple(kinds_out)

    def ctes(self) -> tuple[str, list[object], list[str], list[str]]:
        """The common table expressions, their parameters, and the names of the sets a
        row must be in and of those it must not be in."""
        t = self.table
        mat = _materialized()
        ctes: list[str] = []
        params: list[object] = []
        within: list[str] = []
        outside: list[str] = []
        if self.project is not None:
            one = " AND s.harness = ?" if self.harness is not None else ""
            if self.harness is not None:
                ctes.append("_harnesses(h) AS (SELECT ?)")
                params.append(self.harness)
            else:
                # step from one harness to the next over the session index
                ctes.append(
                    f"_harnesses(h) AS (SELECT min(harness) FROM {t} "
                    f"INDEXED BY {t}_by_session UNION ALL SELECT (SELECT min(harness) "
                    f"FROM {t} INDEXED BY {t}_by_session WHERE harness > _harnesses.h) "
                    f"FROM _harnesses WHERE _harnesses.h IS NOT NULL)")
            # and from one session to the next inside each harness
            ctes.append(
                f"_steps(h, s) AS (SELECT h, (SELECT min(session_id) FROM {t} "
                f"INDEXED BY {t}_by_session WHERE harness = _harnesses.h) FROM _harnesses "
                f"WHERE h IS NOT NULL UNION ALL SELECT _steps.h, (SELECT min(session_id) "
                f"FROM {t} INDEXED BY {t}_by_session WHERE harness = _steps.h "
                f"AND session_id > _steps.s) FROM _steps WHERE _steps.s IS NOT NULL)")
            ctes.append(
                f"_no_label(h, s) AS {mat}(SELECT h, s FROM _steps WHERE s IS NOT NULL "
                f"AND NOT EXISTS (SELECT 1 FROM {STATE}.sessions AS x WHERE x.harness = h "
                f"AND x.session_id = s AND x.label IS NOT NULL))")
            ctes.append(
                f"_project(id) AS {mat}(SELECT r.id FROM {STATE}.sessions AS s "
                f"CROSS JOIN {t} AS r INDEXED BY {t}_by_session WHERE s.label = ?{one} "
                f"AND r.harness = s.harness AND r.session_id = s.session_id "
                f"UNION ALL SELECT r.id FROM _no_label AS u CROSS JOIN {t} AS r "
                f"INDEXED BY {t}_by_session WHERE r.harness = u.h AND r.session_id = u.s "
                f"AND r.label = ?)")
            params += [self.project, *([self.harness] if self.harness is not None else []),
                       self.project]
            within.append("_project")
        if self.harness is not None:
            ctes.append(f"_harness(id) AS {mat}(SELECT id FROM {t} "
                        f"INDEXED BY {t}_by_session WHERE harness = ?)")
            params.append(self.harness)
            within.append("_harness")
        if self.since is not None:
            ctes.append(f"_since(id) AS {mat}(SELECT id FROM {t} "
                        f"INDEXED BY {t}_by_time WHERE time >= ?)")
            params.append(self.since)
            within.append("_since")
        if self.agents_out:
            ctes.append(f"_agents(id) AS {mat}(SELECT id FROM rows "
                        f"INDEXED BY rows_by_agent WHERE agent_id IS NOT NULL)")
            outside.append("_agents")
        if self.kinds_out:
            kinds = ", ".join("?" for _ in self.kinds_out)
            ctes.append(
                f"_kinds(id) AS {mat}(SELECT r.id FROM {STATE}.sessions AS s "
                f"CROSS JOIN {t} AS r INDEXED BY {t}_by_session WHERE s.kind IN ({kinds}) "
                f"AND r.harness = s.harness AND r.session_id = s.session_id)")
            params += list(self.kinds_out)
            outside.append("_kinds")
        return ctes, params, within, outside

    def ranking(self) -> tuple[str, list[object]]:
        """The statement that ranks the matches inside the sets, best first, by score
        alone; its parameters, then the match and how many to take."""
        ctes, params, within, outside = self.ctes()
        fts = f"{self.table}_fts"
        where = [f"{fts} MATCH ?"]
        where += [f"+{fts}.rowid IN (SELECT id FROM {name})" for name in within]
        where += [f"+{fts}.rowid NOT IN (SELECT id FROM {name})" for name in outside]
        head = f"WITH RECURSIVE {', '.join(ctes)} " if ctes else ""
        return (f"{head}SELECT {fts}.rowid, bm25({fts}) AS score FROM {fts} "
                f"WHERE {' AND '.join(where)} ORDER BY score LIMIT ?", params)

    def counting(self) -> tuple[str, list[object]]:
        """The statement that counts the rows inside the sets, and its parameters."""
        ctes, params, within, outside = self.ctes()
        source = within[0] if within else self.table
        where = [f"c.id IN (SELECT id FROM {name})" for name in within[1:]]
        where += [f"c.id NOT IN (SELECT id FROM {name})" for name in outside]
        head = f"WITH RECURSIVE {', '.join(ctes)} " if ctes else ""
        return (f"{head}SELECT count(*) FROM {source} AS c "
                f"WHERE {' AND '.join(where) or '1'}", params)

    def admits(self, harness, session_id, project, at, agent, kind) -> bool:
        """The last look at a row read: whether every filter lets it through, by the
        same project rule as the sets."""
        return ((self.project is None or project == self.project)
                and (self.harness is None or harness == self.harness)
                and (self.since is None or (at is not None and at >= self.since))
                and not (self.agents_out and agent is not None)
                and kind not in self.kinds_out)


def _ranked(conn, sets: _Sets, expr: str, limit: int, *, every_word: bool) -> list[tuple]:
    """The best `limit` matches of `expr` inside `sets`, in `_best`'s order: ranked by
    score inside the sets, only those taken read, then ordered exactly. More are taken
    while the last taken scores the same as the last hit kept, and while the last look
    leaves fewer than `limit`, until none is left."""
    sql, params = sets.ranking()
    take = max(TAKE, 2 * limit)
    while True:
        taken = conn.execute(sql, [*params, expr, take]).fetchall()
        found = [item for item in _read(conn, sets, taken, every_word=every_word)]
        found.sort(key=lambda item: item[:4])
        if len(taken) < take:
            break
        if len(found) >= limit and taken[-1][1] > found[limit - 1][0]:
            break
        take *= 2
    found = found[:limit]
    _snip(conn, sets.table, expr, found)
    return found


def _read(conn, sets: _Sets, taken: list[tuple], *, every_word: bool) -> list[tuple]:
    """The rows `taken` names, read by id with their session's label and kind, those
    the last look lets through."""
    t = sets.table
    if t == "rows":
        extra = "r.agent_id, r.kind, NULL, r.writer"
    else:
        extra = f"NULL, '{RESULT}', r.failed, NULL"
    scores = {rid: score for rid, score in taken}
    found = []
    ids = list(scores)
    for at in range(0, len(ids), READ_CHUNK):
        chunk = ids[at:at + READ_CHUNK]
        marks = ", ".join("?" for _ in chunk)
        sql = (f"SELECT r.id, r.harness, r.session_id, coalesce(s.label, r.label), r.time, "
               f"r.key, {extra}, coalesce(r.held_in, 'live'), s.kind FROM {t} AS r "
               f"LEFT JOIN {STATE}.sessions AS s ON s.harness = r.harness "
               f"AND s.session_id = r.session_id WHERE r.id IN ({marks})")
        for row in conn.execute(sql, chunk):
            facts, kind = row[:11], row[11]
            (_rid, harness, sid, project, when, _key, agent, *_rest) = facts
            if sets.admits(harness, sid, project, when, agent, kind):
                found.append(_found(t, (*facts, scores[row[0]]), None,
                                    every_word=every_word))
    return found


def _snip(conn, table: str, expr: str, found: list[tuple]) -> None:
    """Set each kept hit's snippet, read for its row alone."""
    fts = f"{table}_fts"
    sql = (f"SELECT snippet({fts}, 0, ?, ?, ?, ?) FROM {fts} "
           f"WHERE {fts} MATCH ? AND {fts}.rowid = ?")
    for n, item in enumerate(found):
        row = conn.execute(sql, (SNIPPET_OPEN, SNIPPET_CLOSE, SNIPPET_CUT, SNIPPET_TOKENS,
                                 expr, item[3])).fetchone()
        hit = item[-1]
        found[n] = (*item[:-1], dataclasses.replace(
            hit, snippet=" ".join(str(row[0] if row else "").split())))


def _best(conn, filters: Mapping[str, _Filters | _Sets], expr: str, limit: int, *,
          every_word: bool) -> list[tuple]:
    """The best `limit` hits of `expr` over every table in `filters`, each a tuple whose
    first four items order it and whose third and fourth name its row."""
    found = []
    for table, table_filters in filters.items():
        if isinstance(table_filters, _Sets):
            found += _ranked(conn, table_filters, expr, limit, every_word=every_word)
        else:
            found += _hits(conn, table, expr, table_filters, limit, every_word=every_word)
    found.sort(key=lambda item: item[:4])
    return found[:limit]


def _count(conn, table: str, filters: _Filters) -> int:
    """The rows `filters` let through in `table`: those its plain clauses admit, less
    those of the sessions whose kind it leaves out (scratch, fork, child), counted from the
    session table's few rows of those kinds so the count never looks a kind up row by
    row."""
    total = conn.execute(f"SELECT count(*) FROM {table} AS r WHERE "
                         f"{filters.where(kinds=False)}", filters.params).fetchone()[0]
    if filters.kinds_out:
        total -= conn.execute(
            f"SELECT count(*) FROM {STATE}.sessions AS s JOIN {table} AS r "
            f"ON r.harness = s.harness AND r.session_id = s.session_id "
            f"WHERE s.kind IN ({filters._kinds()}) AND {filters.where(kinds=False)}",
            filters.params).fetchone()[0]
    return int(total)


def _counted(conn, table: str, filters: _Filters | _Sets) -> int:
    """The rows a table's filters let through: from the sets where the search has them,
    else by today's count."""
    if isinstance(filters, _Sets):
        sql, params = filters.counting()
        return int(conn.execute(sql, params).fetchone()[0])
    return _count(conn, table, filters)


def _has_sessions(conn) -> bool:
    return conn.execute(f"SELECT 1 FROM {STATE}.sqlite_master WHERE type = 'table' "
                        "AND name = 'sessions'").fetchone() is not None


def old_session_scope(env: Mapping[str, str] | None = None) -> OldSessions:
    """What memory's config reads and, when it leaves out old sessions, the cutoff."""
    from moxi.config import ConfigError

    from . import importer, old_sessions, settings

    try:
        config = settings.read(env)
    except ConfigError:
        return OldSessions(is_on=None)
    is_on = old_sessions.is_on(config)
    return OldSessions(is_on=is_on, before=None if is_on else _setup_moment(env),
                       imported_from=importer.imported_from(config))


def _setup_moment(env) -> float | None:
    from . import old_sessions

    try:
        return old_sessions.read_moment(env)
    except old_sessions.settle_errors():
        return None


def missing_index(scope: OldSessions, env: Mapping[str, str] | None = None) -> tuple[str, str]:
    """The explanation and command for a missing generation."""
    import os
    import shlex
    import subprocess

    from .setup import INGEST_LINE, SETUP_LINE

    if scope.imported_from is not None:
        source = (subprocess.list2cmdline([scope.imported_from]) if os.name == "nt"
                  else shlex.quote(scope.imported_from))
        return "The imported index is gone.", f"moxi memory import {source}"
    if scope.before is None:
        from . import old_sessions

        try:
            moment = old_sessions.read_moment(env)
        except old_sessions.settle_errors():
            return ("There is nothing to search yet. Memory can't read its setup record.",
                    "moxi doctor memory")
        if moment is None:
            return "Memory isn't set up yet, so there is nothing to search.", SETUP_LINE
    return "There is nothing to search yet.", INGEST_LINE


def filling(conn, *, scope: OldSessions | None = None, records=None) -> Filling | None:
    """Progress while the first read of the configured sessions is unfinished."""
    import json

    from . import old_sessions, roots
    from .ingest import COMPRESSED

    if scope is not None and scope.is_on and old_sessions.is_marked(conn):
        return Filling(0, None, restarting=True)
    if index.meta_get(conn, "first_read") == "1":
        return None
    read = conn.execute("SELECT count(*) FROM sources WHERE cursor IS NOT NULL OR reuse = ?",
                        (json.dumps(COMPRESSED),)).fetchone()[0]
    listed = [int(v) for (v,) in conn.execute(
        "SELECT value FROM meta WHERE key GLOB 'listed.*'") if str(v).isdigit()]
    if records is None:
        records = roots.read_all(conn)
    blocked = tuple(sorted({rec.path for recs in records.values() for rec in recs
                            if rec.in_config and rec.held_in == "live"
                            and (rec.why == roots.OFFLINE or
                                 rec.why == roots.FAILED and not rec.listed_whole)}))
    has_retained = not (listed or read) and conn.execute(
        "SELECT 1 FROM rows UNION ALL SELECT 1 FROM tails LIMIT 1").fetchone() is not None
    return Filling(int(read), max(sum(listed), int(read)) if listed else None, blocked,
                   has_retained=has_retained)


def rebuilding(env: Mapping[str, str] | None = None) -> float | None:
    """The start time of a rebuild that is running, or None. Tests the rebuild lock and
    lets it go at once; never the writer lock."""
    running = index.rebuild_running(env)
    if running is None:
        return None
    return running.started if running.started is not None else 0.0


class SearchStopped(Exception):
    """A search's `should_stop` said yes: it gives no answer. No kind of
    `IndexUnreadable`."""


class _TimeUp(Exception):
    """The search's time ran out: it answers with what it has, as partial."""


class _Clock:
    """A search's deadline and its stop, looked at before each statement and, through
    SQLite's progress handler, inside one. Once `should_stop` says yes it stays said."""

    def __init__(self, timeout_s: float | None, should_stop):
        self.ends = (None if timeout_s is None
                     else time.monotonic() + max(0.0, float(timeout_s)))
        self.should_stop = should_stop
        self.stopped = False

    def is_up(self) -> bool:
        return self.ends is not None and time.monotonic() >= self.ends

    def is_stopped(self) -> bool:
        if not self.stopped and self.should_stop is not None and self.should_stop():
            self.stopped = True
        return self.stopped

    def look(self) -> None:
        """Raise `SearchStopped` once stopped, else `_TimeUp` once the time is up."""
        if self.is_stopped():
            raise SearchStopped("the search was stopped")
        if self.is_up():
            raise _TimeUp

    def on_error(self) -> None:
        """At an error: a stop or the time up is what it is, never an unreadable
        index. Returns when it is neither."""
        self.look()

    def on_progress(self) -> int:
        return 1 if self.is_stopped() or self.is_up() else 0

    def watch(self, conn) -> None:
        from .state import PROGRESS_STEPS

        if self.ends is not None or self.should_stop is not None:
            conn.set_progress_handler(self.on_progress, PROGRESS_STEPS)

    def left_s(self) -> float:
        return max(0.0, self.ends - time.monotonic()) if self.ends is not None else 0.0


class _Watched:
    """A reader's connection whose every statement first looks at the clock and, with
    a deadline, waits for SQLite's lock only for what is left of it."""

    def __init__(self, conn, clock: _Clock):
        self._conn = conn
        self._clock = clock

    def execute(self, sql, params=()):
        self._clock.look()
        if self._clock.ends is not None:
            index.set_busy_wait(self._conn, self._clock.left_s())
        return self._conn.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._conn, name)


class _Answer:
    """What a search has read so far: each finished pass's hits, and the facts."""

    def __init__(self, limit: int, scope: OldSessions, *, multi: bool):
        self.limit = limit
        self.scope = scope
        self.multi = multi
        self.every: dict[str, list[tuple]] = {}
        self.any: dict[str, list[tuple]] | None = None
        self.rows: int | None = None
        self.fill: Filling | None = None
        self.unread: tuple[str, ...] = ()
        self.generation: int | None = None

    def hits(self) -> tuple[list[tuple], bool]:
        found = _merged(self.every, self.limit)
        widened = False
        if self.any is not None:
            shown = {item[2:4] for item in found}
            more = [item for item in _merged(self.any, self.limit)
                    if item[2:4] not in shown][:self.limit - len(found)]
            widened = bool(more)
            found += more
        return found, widened

    def widens(self) -> bool:
        return self.multi and len(_merged(self.every, self.limit)) < self.limit


def _merged(parts: Mapping[str, list[tuple]], limit: int) -> list[tuple]:
    found = [item for part in parts.values() for item in part]
    found.sort(key=lambda item: item[:4])
    return found[:limit]


def search(query: str, *, project: str | None = None,
           since: float | int | datetime | None = None, harness: str | None = None,
           results: bool = False, subagents: bool = False, scratch: bool = False,
           forks: bool = False, limit: int = 10, counted: bool = True,
           timeout_s: float | None = None, should_stop=None,
           env: Mapping[str, str] | None = None) -> Result:
    """Search the index for `query` and return the best `limit` hits: those holding
    every token first, then, when they are fewer than `limit`, those holding any token
    to fill the list (`Result.widened` says whether any was added).

    `project` keeps hits of that project label, `since` those at or after that time
    (seconds since the epoch, or a datetime), `harness` those of that harness
    (`antigravity`, `chat`, `claude`, `codex`, `copilot`, `grok`, `muse`, `opencode` or `pi`).
    `results`
    searches tier 2, the ends of tool results, too; `subagents` subagent rows too; `scratch` scratch-kind sessions too;
    `forks` fork-kind sessions too. `counted` asks for `Result.rows`, how many rows the
    filters let through; without it `rows` is None.

    `timeout_s` bounds the whole search, the opening included: when it runs out the
    search returns what it has, with `Result.partial` true (see `Result`). `should_stop`
    is a function looked at before each statement and inside one: once it says yes the
    search raises `SearchStopped`, also when the time is up too.

    Raises `IndexMissing` when there is no index, `IndexUnreadable` when there is one
    that can't be read, and `StateUnreadable` (an `IndexUnreadable`) when the index reads
    but memory's state store doesn't. A query with no token in it finds nothing.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError(f"limit is {limit!r}: give a whole number of hits, at least 1")
    since_at = since_seconds(since)
    tokens = cut(query)
    clock = _Clock(timeout_s, should_stop)
    rebuild_at = rebuilding(env)
    scope = old_session_scope(env)
    answer = _Answer(limit, scope, multi=len(tokens) > 1)
    partial = False
    try:
        _search(answer, clock, tokens, env=env, project=project, since_at=since_at,
                harness=harness, results=results, subagents=subagents, scratch=scratch,
                forks=forks, counted=counted)
    except _TimeUp:
        partial = True
    found, widened = answer.hits()
    return Result(hits=tuple(item[-1] for item in found), rows=answer.rows, tokens=tokens,
                  filling=answer.fill, rebuilding=rebuild_at,
                  generation=answer.generation, unread=answer.unread, widened=widened,
                  old_sessions=scope, partial=partial)


def _search(answer: _Answer, clock: _Clock, tokens: tuple[str, ...], *, env, project,
            since_at, harness, results, subagents, scratch, forks, counted) -> None:
    """Read `answer` step by step: the index opened, its facts, each pass, the count.
    Raises `_TimeUp` when the time runs out, leaving what was read in `answer`."""
    import sqlite3

    clock.look()
    try:
        reader = index.open_read(env, read_only=True, deadline=clock.ends)
    except IndexUnreadable:
        clock.on_error()
        raise
    try:
        clock.look()  # a stop during the opening is seen once it ends
        answer.generation = reader.generation
        raw = reader.conn
        clock.watch(raw)
        conn = _Watched(raw, clock)
        try:
            with_state = reader.attach_state(STATE) and _has_sessions(conn)
        except sqlite3.DatabaseError as exc:
            clock.on_error()
            from . import state

            raise StateUnreadable(f"{state.path(env)}: {exc}") from None
        try:
            # every statement of the search reads the one snapshot
            conn.execute("BEGIN")
            _read_all(conn, answer, clock, tokens, project=project, since_at=since_at,
                      harness=harness, results=results, subagents=subagents,
                      scratch=scratch, forks=forks, counted=counted,
                      with_state=with_state)
        except sqlite3.DatabaseError as exc:
            clock.on_error()
            raise IndexUnreadable(f"{reader.path}: {exc}") from None
        finally:
            raw.set_progress_handler(None, 0)
            if raw.in_transaction:
                raw.execute("ROLLBACK")
    finally:
        reader.close()


def _read_all(conn, answer: _Answer, clock: _Clock, tokens: tuple[str, ...], *, project,
              since_at, harness, results, subagents, scratch, forks, counted,
              with_state) -> None:
    from . import roots

    tables = ("rows", "tails") if results else ("rows",)
    filters: dict[str, _Filters | _Sets] = {
        table: _Filters("r", project=project, since=since_at, harness=harness,
                        subagents=subagents, scratch=scratch, forks=forks,
                        with_state=with_state, has_agent=table == "rows")
        for table in tables}
    if sets_usable(conn, with_state=with_state):
        filters = {table: _Sets(table, project=project, since=since_at, harness=harness,
                                subagents=subagents, kinds_out=table_filters.kinds_out)
                   for table, table_filters in filters.items()}
    # the cheap facts first, so a search out of time nearly always has them
    records = roots.read_all(conn)
    fill = filling(conn, scope=answer.scope, records=records)
    unread = tuple(roots.not_read_yet(records))
    answer.fill, answer.unread = fill, unread
    if tokens:
        _passes(conn, answer, answer.every, filters, match_every(tokens), every_word=True)
        if answer.widens():
            answer.any = {}
            _passes(conn, answer, answer.any, filters, match(tokens), every_word=False)
    if counted:
        clock.look()
        answer.rows = sum(_counted(conn, table, table_filters)
                          for table, table_filters in filters.items())


def _passes(conn, answer: _Answer, into: dict[str, list[tuple]],
            filters: Mapping[str, _Filters | _Sets], expr: str, *, every_word: bool) -> None:
    """One pass over each table in turn, each recorded in `into` once ranked and read."""
    for table, table_filters in filters.items():
        into[table] = _best(conn, {table: table_filters}, expr, answer.limit,
                            every_word=every_word)


def stamp(epoch: float | None) -> str:
    """Seconds since the epoch as UTC `YYYY-MM-DDTHH:MM:SSZ`, the form
    `moxi sessions read --around` takes back; `-` for none."""
    if epoch is None:
        return "-"
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))  # noqa: MX7 -- the UTC stamp --around takes back


__all__ = ["MAX_TOKENS", "Hit", "Filling", "Result", "IndexMissing", "IndexUnreadable",
           "SearchStopped", "StateUnreadable", "cut", "match", "match_every", "since_seconds", "filling",
           "rebuilding", "search", "stamp", "token_char"]
