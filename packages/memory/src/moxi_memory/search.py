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
    filters. `tokens`: the query as searched. `filling`: a `Filling` while the first full
    read hasn't finished, else None. `rebuilding`: the start time of a rebuild that is
    running (seconds since the epoch; 0.0 when it hasn't written its time yet), else
    None. `generation`: the index generation read. `unread`: the archive folders sessions'
    config named at the last walk that no run they answered has listed whole, whose
    sessions are not in these results. `widened`: whether hits holding only some of the
    query's tokens were added after those holding every token; False when none was.
    """

    hits: tuple[Hit, ...]
    rows: int
    tokens: tuple[str, ...]
    filling: Filling | None
    rebuilding: float | None
    generation: int
    unread: tuple[str, ...] = ()
    widened: bool = False
    old_sessions: OldSessions = OldSessions()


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
    found = []
    for (rid, harness, sid, label, at, key, agent, kind, failed, wrote, held_in, snippet,
         score) in conn.execute(sql, params):
        tier: int | str = 2 if table == "tails" else ("subagent" if agent else 1)
        found.append((score, -(at if at is not None else float("-inf")),
                      0 if table == "rows" else 1, rid,
                      Hit(harness=harness, session_id=sid, agent_id=agent, time=at,
                          project=label, kind=kind, tier=tier,
                          snippet=" ".join(str(snippet or "").split()), key=key,
                          score=float(score),
                          failed=None if failed is None else bool(failed),
                          writer=wrote, every_word=every_word,
                          held_in=str(held_in or "live"))))
    return found


def _best(conn, filters: Mapping[str, _Filters], expr: str, limit: int, *,
          every_word: bool) -> list[tuple]:
    """The best `limit` hits of `expr` over every table in `filters`, each a tuple whose
    first four items order it and whose third and fourth name its row."""
    found = []
    for table, table_filters in filters.items():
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


def search(query: str, *, project: str | None = None,
           since: float | int | datetime | None = None, harness: str | None = None,
           results: bool = False, subagents: bool = False, scratch: bool = False,
           forks: bool = False, limit: int = 10, env: Mapping[str, str] | None = None) -> Result:
    """Search the index for `query` and return the best `limit` hits: those holding
    every token first, then, when they are fewer than `limit`, those holding any token
    to fill the list (`Result.widened` says whether any was added).

    `project` keeps hits of that project label, `since` those at or after that time
    (seconds since the epoch, or a datetime), `harness` those of that harness
    (`antigravity`, `chat`, `claude`, `codex`, `copilot`, `grok`, `muse`, `opencode` or `pi`).
    `results`
    searches tier 2, the ends of tool results, too; `subagents` subagent rows too; `scratch` scratch-kind sessions too;
    `forks` fork-kind sessions too.

    Raises `IndexMissing` when there is no index, `IndexUnreadable` when there is one
    that can't be read, and `StateUnreadable` (an `IndexUnreadable`) when the index reads
    but memory's state store doesn't. A query with no token in it finds nothing.
    """
    import sqlite3

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError(f"limit is {limit!r}: give a whole number of hits, at least 1")
    since_at = since_seconds(since)
    tokens = cut(query)
    rebuild_at = rebuilding(env)
    scope = old_session_scope(env)
    with index.open_read(env) as reader:
        conn = reader.conn
        try:
            with_state = reader.attach_state(STATE) and _has_sessions(conn)
        except sqlite3.DatabaseError as exc:
            from . import state

            raise StateUnreadable(f"{state.path(env)}: {exc}") from None
        try:
            tables = ("rows", "tails") if results else ("rows",)
            filters = {table: _Filters("r", project=project, since=since_at,
                                       harness=harness, subagents=subagents,
                                       scratch=scratch, forks=forks, with_state=with_state,
                                       has_agent=table == "rows")
                       for table in tables}
            found = []
            widened = False
            if tokens:
                found = _best(conn, filters, match_every(tokens), limit, every_word=True)
                if len(tokens) > 1 and len(found) < limit:
                    shown = {item[2:4] for item in found}
                    more = [item for item in _best(conn, filters, match(tokens), limit,
                                                   every_word=False)
                            if item[2:4] not in shown][:limit - len(found)]
                    widened = bool(more)
                    found += more
            rows = sum(_count(conn, table, table_filters)
                       for table, table_filters in filters.items())
            from . import roots

            records = roots.read_all(conn)
            fill = filling(conn, scope=scope, records=records)
            unread = tuple(roots.not_read_yet(records))
        except sqlite3.DatabaseError as exc:
            raise IndexUnreadable(f"{reader.path}: {exc}") from None
        generation = reader.generation
    hits = tuple(item[-1] for item in found)
    return Result(hits=hits, rows=rows, tokens=tokens, filling=fill,
                  rebuilding=rebuild_at, generation=generation, unread=unread,
                  widened=widened, old_sessions=scope)


def stamp(epoch: float | None) -> str:
    """Seconds since the epoch as UTC `YYYY-MM-DDTHH:MM:SSZ`, the form
    `moxi sessions read --around` takes back; `-` for none."""
    if epoch is None:
        return "-"
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))  # noqa: MX7 -- the UTC stamp --around takes back


__all__ = ["MAX_TOKENS", "Hit", "Filling", "Result", "IndexMissing", "IndexUnreadable",
           "StateUnreadable", "cut", "match", "match_every", "since_seconds", "filling",
           "rebuilding", "search", "stamp", "token_char"]
