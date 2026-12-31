"""Search: the query cut and its quoting, ranking, the filters, scratch sessions in every
tier, the states that leave an answer incomplete, a missing index, the writer lock it
never takes, and the library's answer."""

import os
import re
import sqlite3
import subprocess
import sys
import textwrap
import time

import pytest
from moxi import files
from moxi_sessions import api as sessions

from moxi_memory import api, index, ingest, links, search, state, table

T = sessions.testing

#: Queries measured to crash FTS5 when passed to MATCH as typed.
CRASHING = [
    "foo.bar()", "C++ template", "-flag", "user@host:/path", '"unterminated',
    "docker-compose port mapping", "what is the port mapping", "NEAR sqlite", "a AND OR b",
    "path/to/file.py:42", "(", ")", "*", "^start", "col:value", "a + b", "x NOT y",
    "'single'", "\\", '"' * 7, "\x00nul", "{brace}", "[bracket]", "á", "́",
    "è́", "emoji \U0001F600 here", "", "   ", "?!.,;", "OR", "AND", "NOT",
]


class FakeLauncher:
    def __init__(self, answers=None):
        self.answers = answers or {}

    def launch_kind(self, session_id, timeout_s=1.0):
        return self.answers.get(session_id)


def config(**over):
    base = {"harnesses": ["claude", "codex", "opencode"], "index.include_subagents": False,
            "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    base.update(over)
    return base


def run(mode="walk", harness=None, sid=None, *, kinds=None, **kw):
    kw.setdefault("config", config())
    kw.setdefault("launcher", links.Link(links.READY, FakeLauncher(kinds))
                  if kinds is not None else links.Link(links.NONE))
    kw.setdefault("then", lambda args: None)
    return ingest.run(mode, harness, sid, **kw)


def claude(n, *, start=1_700_000_000.0, **kw):
    sid = f"0190b000-0000-7000-8000-{n:012d}"
    t = T.ClaudeTranscript(sessions.root("claude"), session_id=sid, start=start, **kw)
    t._count = 1000 * n
    return t


def keys(result):
    return [(h.harness, h.session_id) for h in result.hits]


class Holder:
    """A child process that runs `code` and prints `ready`, then waits to be told to
    go."""

    def __init__(self, code: str):
        body = textwrap.indent(textwrap.dedent(code), "    ")
        script = ("import os, sys\nfrom moxi_memory import index, state\n"
                  f"def main():\n{body}\nmain()\n")
        self.proc = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True)
        line = self.proc.stdout.readline().strip()
        if line != "ready":
            self.proc.kill()
            raise AssertionError(f"holder said {line!r}: {self.proc.stderr.read()}")

    def release(self) -> int:
        self.proc.stdin.close()
        return self.proc.wait(timeout=30)


# -- the query --------------------------------------------------------------------------

@pytest.fixture
def fts():
    conn = sqlite3.connect(":memory:")
    conn.execute(f"CREATE VIRTUAL TABLE t USING fts5(text, tokenize = '{index.TOKENIZER}')")
    conn.executemany("INSERT INTO t (text) VALUES (?)", [
        ("docker-compose port mapping conflicts on 5432",),
        ("foo.bar() returns None when the cache is cold",),
        ("ssh user@host:/path/to/file.py:42 for the rsync leg",),
    ])
    yield conn
    conn.close()


@pytest.mark.parametrize("query", CRASHING)
def test_no_typed_punctuation_breaks_a_query(query, fts):
    tokens = search.cut(query)
    if tokens:
        fts.execute("SELECT count(*) FROM t WHERE t MATCH ?",
                    (search.match(tokens),)).fetchone()


def test_the_raw_crash_cases_really_crash(fts):
    crashed = 0
    for query in CRASHING[:10]:
        try:
            fts.execute("SELECT count(*) FROM t WHERE t MATCH ?", (query,)).fetchone()
        except sqlite3.OperationalError:
            crashed += 1
    assert crashed >= 6


@pytest.mark.parametrize("query", CRASHING)
def test_a_punctuation_query_runs_against_a_real_index(query):
    t = claude(1)
    t.user("foo.bar() and a C++ template")
    t.write()
    run()
    result = api.search(query)
    assert result.rows == 1


def test_the_cut_matches_the_tokenizer_on_every_printable_ascii_and_latin_character():
    conn = sqlite3.connect(":memory:")
    conn.execute(f"CREATE VIRTUAL TABLE t USING fts5(x, tokenize = 'unicode61 "
                 "remove_diacritics 2')")
    conn.execute("CREATE VIRTUAL TABLE v USING fts5vocab(t, 'instance')")
    samples = [f"ab{chr(c)}cd" for c in range(0x20, 0x250)]
    samples += ["snake_case_name", "foo.bar()", "café naïve", "C++", "a-b/c:d"]
    conn.executemany("INSERT INTO t (rowid, x) VALUES (?, ?)", list(enumerate(samples)))
    for doc, text in enumerate(samples):
        theirs = [term for (term,) in conn.execute(
            "SELECT term FROM v WHERE doc = ? ORDER BY offset", (doc,))]
        ours = [fold(t) for t in search.cut(text)]
        assert ours == [fold(t) for t in theirs], text


def fold(token):
    """A token as the tokenizer stores it, near enough to compare: lower case, with no
    diacritics."""
    import unicodedata

    plain = unicodedata.normalize("NFKD", token.lower())
    return "".join(ch for ch in plain if not unicodedata.combining(ch))


def test_tokens_are_quoted_kept_once_and_or_joined():
    assert search.cut("Port port PORT mapping") == ("Port", "mapping")
    assert search.match(('a"b', "c")) == '"a""b" OR "c"'
    assert search.cut("snake_case") == ("snake", "case")
    assert len(search.cut(" ".join(f"w{i}" for i in range(500)))) == search.MAX_TOKENS
    assert search.cut(None) == ()


def test_any_token_finds_a_row_and_a_stemmed_query_finds_other_forms():
    t = claude(1)
    t.user("the widget runs fast")
    t.assistant("unrelated sentence entirely")
    t.write()
    run()
    assert [h.snippet for h in api.search("running").hits] == ["the widget «runs» fast"]
    assert len(api.search("widget entirely").hits) == 2


def test_ranking_is_bm25_then_newest_then_row_id():
    t = claude(1, step=60.0)
    t.user("zebra")
    t.user("zebra")
    t.user("zebra zebra zebra and the zebra")
    t.write()
    run()
    hits = api.search("zebra").hits
    assert hits[0].snippet.count("«zebra»") == 4
    assert hits[1].time > hits[2].time      # a tie goes to the newer row


# -- every word first, topped up ---------------------------------------------------------

def any_word_snippets(words):
    """The snippets of the any-word search alone, best first, read from the index."""
    with index.open_read() as reader:
        return [snippet for (snippet,) in reader.conn.execute(
            "SELECT snippet(rows_fts, 0, ?, ?, ?, ?) FROM rows_fts WHERE rows_fts MATCH ? "
            "ORDER BY bm25(rows_fts)",
            (search.SNIPPET_OPEN, search.SNIPPET_CLOSE, search.SNIPPET_CUT,
             search.SNIPPET_TOKENS, search.match(search.cut(words))))]


def test_every_word_is_quoted_and_joined_by_fts5s_implicit_and():
    assert search.match_every(('a"b', "c")) == '"a""b" "c"'


def test_the_row_with_every_word_comes_first_then_rows_with_any_word():
    t = claude(1, step=60.0)
    t.user("zebra zebra zebra zebra")
    t.user("a zebra met an okapi by the long winding river at dusk")
    t.user("okapi okapi okapi")
    t.write()
    run()
    result = api.search("zebra okapi")
    assert [h.every_word for h in result.hits] == [True, False, False]
    assert "«okapi»" in result.hits[0].snippet and "«zebra»" in result.hits[0].snippet
    assert result.widened
    assert any_word_snippets("zebra okapi")[0] != result.hits[0].snippet


def test_every_word_hits_that_fill_the_limit_are_not_widened():
    t = claude(1)
    t.user("zebra okapi one")
    t.user("zebra okapi two")
    t.user("zebra alone")
    t.write()
    run()
    result = api.search("zebra okapi", limit=2)
    assert len(result.hits) == 2 and all(h.every_word for h in result.hits)
    assert not result.widened


def test_widened_only_when_a_hit_holding_some_words_was_added():
    t = claude(1)
    t.user("zebra okapi together")
    t.user("nothing to do with either")
    t.write()
    run()
    result = api.search("zebra okapi")
    assert [h.every_word for h in result.hits] == [True]
    assert not result.widened
    one = api.search("zebra")               # one word is one search
    assert [h.every_word for h in one.hits] == [True] and not one.widened


def test_with_no_row_holding_every_word_the_list_is_any_words():
    t = claude(1, step=60.0)
    t.user("zebra zebra here")
    t.user("an okapi there")
    t.write()
    run()
    result = api.search("zebra okapi")
    assert result.widened and not any(h.every_word for h in result.hits)
    assert [h.snippet for h in result.hits] == any_word_snippets("zebra okapi")


def test_a_filled_list_counts_every_tier_once():
    t = claude(1)
    call = t.request().tool_use("Bash", {"command": "ls"})
    t.tool_result(call, "zebra okapi in the output")
    t.user("zebra by itself")
    t.write()
    run()
    result = api.search("zebra okapi", results=True)
    assert [(h.tier, h.every_word) for h in result.hits] == [(2, True), (1, False)]
    assert result.widened


# -- the answer -------------------------------------------------------------------------

def test_an_empty_answer_says_how_many_rows_were_searched():
    t = claude(1)
    t.user("alpha")
    t.assistant("beta")
    t.write()
    run()
    result = api.search("gamma")
    assert result.hits == () and result.rows == 2
    assert result.filling is None and result.rebuilding is None


def test_a_missing_index_raises_and_an_unreadable_one_too():
    with pytest.raises(api.IndexMissing):
        api.search("anything")
    run()
    path = index.db_path(index.current())
    for suffix in ("-wal", "-shm"):
        try:
            os.remove(f"{path}{suffix}")
        except FileNotFoundError:
            pass
    path.write_bytes(b"this is not a database at all, not even close" * 100)
    with pytest.raises(api.IndexUnreadable):
        api.search("anything")


def test_a_search_during_the_first_full_read_says_it_is_still_filling():
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "listed.claude", 5)
        conn.execute("INSERT INTO sources (harness, source, cursor) "
                     "VALUES ('claude', 'one', '{}')")
        conn.close()
    result = api.search("anything")
    assert result.filling == search.Filling(1, 5)


def test_the_first_walk_records_how_many_sources_it_listed():
    for n in (1, 2, 3):
        t = claude(n)
        t.user("x")
        t.write()
    run(config=config(harnesses=["claude"]))
    with index.open_read() as r:
        assert index.meta_get(r.conn, "listed.claude") == "3"
        assert search.filling(r.conn) is None


def test_a_search_during_a_rebuild_says_a_rebuild_is_running():
    t = claude(1)
    t.user("hello")
    t.write()
    run()
    holder = Holder("""
        with index.writer() as w:
            with w.rebuilding():
                print('ready', flush=True)
                sys.stdin.read()
    """)
    try:
        result = api.search("hello")
        assert result.rebuilding is not None and abs(result.rebuilding - time.time()) < 60
        assert len(result.hits) == 1
    finally:
        assert holder.release() == 0
    assert api.search("hello").rebuilding is None


def test_a_crashed_rebuilds_entry_reads_as_none_also_with_a_live_process_id():
    run()
    with files.lock(index.rebuild_lock_path(), timeout_s=0):
        pass
    sc = state.connect()
    state.write_entry(sc, time.time() - 600, os.getpid())
    assert api.search("anything").rebuilding is None
    sc.close()


def test_a_search_never_takes_the_writer_lock(monkeypatch):
    t = claude(1)
    t.user("hello")
    t.write()
    run()
    holder = Holder("""
        with index.writer():
            print('ready', flush=True)
            sys.stdin.read()
    """)
    try:
        taken = []
        real = files.lock
        monkeypatch.setattr(files, "lock", lambda path, **kw: taken.append(path) or real(
            path, **kw))
        assert len(api.search("hello").hits) == 1
        api.status(with_backlog=False)
        assert taken == []
    finally:
        assert holder.release() == 0


def test_a_search_that_opened_the_old_generation_reads_it_to_the_end(monkeypatch):
    kept = claude(1)
    kept.user("needle kept")
    kept.write()
    gone = claude(2)
    gone.user("needle gone")
    gone.write()
    run()
    os.remove(gone.path)
    old = index.current()
    real = search._counted

    def rebuild_between(conn, table_name, filters):
        if table_name == "rows":
            run("rebuild")        # switches the pointer while this search reads
            assert index.current() != old
        return real(conn, table_name, filters)

    monkeypatch.setattr(search, "_counted", rebuild_between)
    result = api.search("needle")
    assert result.generation == old and len(result.hits) == 2 and result.rows == 2
    monkeypatch.setattr(search, "_counted", real)
    assert old in index.generations()        # left for the next child
    assert [h.snippet for h in api.search("needle").hits] == ["«needle» kept"]
    run()
    assert old not in index.generations()


# -- the filters ------------------------------------------------------------------------

def test_project_since_harness_and_limit(tmp_path):
    for name in ("alpha", "beta"):
        (tmp_path / name / ".git").mkdir(parents=True)
    a = claude(1, cwd=str(tmp_path / "alpha"), start=1_700_000_000.0)
    a.user("shared word one")
    a.write()
    b = claude(2, cwd=str(tmp_path / "beta"), start=1_800_000_000.0)
    b.user("shared word two")
    b.write()
    r = T.CodexRollout(sessions.root("codex"))
    r.turn()
    r.user("shared word codex")
    r.write()
    run()
    assert keys(api.search("shared", project="alpha")) == [("claude", a.session_id)]
    assert api.search("shared", project="alpha").rows == 1
    assert ("claude", b.session_id) in keys(api.search("shared", since=1_750_000_000))
    assert ("claude", a.session_id) not in keys(api.search("shared",
                                                           since=1_750_000_000))
    assert {h.harness for h in api.search("shared", harness="codex").hits} == {"codex"}
    assert len(api.search("shared", limit=1).hits) == 1
    with pytest.raises(ValueError):
        api.search("shared", limit=0)


def test_results_search_tool_result_tails_only_when_asked():
    t = claude(1)
    call = t.request().tool_use("Bash", {"command": "ls"})
    t.tool_result(call, "quokka.txt", is_error=True)
    t.write()
    run()
    assert api.search("quokka").hits == ()
    hits = api.search("quokka", results=True).hits
    assert [(h.tier, h.kind, h.failed) for h in hits] == [(2, "result", True)]


def test_subagents_only_when_asked():
    t = claude(1)
    t.user("main words")
    sub = t.subagent("a0190b0000000001")
    sub.user("narwhal subagent words")
    t.write()
    run(config=config(**{"index.include_subagents": True}))
    assert api.search("narwhal").hits == ()
    hit, = api.search("narwhal", subagents=True).hits
    assert (hit.tier, hit.session_id, hit.agent_id) == ("subagent", t.session_id,
                                                        "a0190b0000000001")


# -- launch kinds -----------------------------------------------------------------------

def test_a_scratch_session_is_found_only_with_scratch_in_every_tier():
    t = claude(1)
    t.user("ocelot prompt")
    call = t.request().tool_use("Bash", {"command": "ls"})
    t.tool_result(call, "ocelot output")
    t.assistant("ocelot answer")
    sub = t.subagent("a0190b0000000002")
    sub.user("ocelot subagent")
    t.write()
    run(kinds={t.session_id: "scratch"}, config=config(**{"index.include_subagents": True}))
    assert api.search("ocelot", results=True, subagents=True).hits == ()
    assert api.search("ocelot", results=True, subagents=True).rows == 0
    tiers = {h.tier for h in api.search("ocelot", results=True, subagents=True,
                                        scratch=True).hits}
    assert tiers == {1, 2, "subagent"}
    assert {h.tier for h in api.search("ocelot", scratch=True).hits} == {1}


@pytest.mark.parametrize("kind", ["fork", "child"])
def test_a_fork_or_child_session_is_found_only_with_forks_in_every_tier(kind):
    t = claude(1)
    t.user("quokka prompt")
    call = t.request().tool_use("Bash", {"command": "ls"})
    t.tool_result(call, "quokka output")
    t.assistant("quokka answer")
    t.write()
    run(kinds={t.session_id: kind}, config=config(**{"index.include_subagents": True}))
    assert api.search("quokka", results=True).hits == ()
    assert api.search("quokka", results=True).rows == 0
    assert api.search("quokka", results=True, scratch=True).hits == ()
    tiers = {h.tier for h in api.search("quokka", results=True, forks=True).hits}
    assert tiers == {1, 2}


def test_project_seat_one_off_and_no_kind_sessions_are_found_by_default():
    kinds = {}
    for n, kind in enumerate(("project", "seat", "one-off", None), 1):
        t = claude(n, entrypoint="sdk-cli" if kind is None else "cli")  # one headless
        t.user("pangolin")
        t.assistant("answered")
        t.write()
        kinds[t.session_id] = kind
    r = T.CodexRollout(sessions.root("codex"))
    r.turn()
    r.user("pangolin from codex exec")
    r.write()
    run(kinds=kinds)
    assert len(api.search("pangolin").hits) == 5


def test_a_kind_learned_after_the_rows_were_written_applies_at_the_next_search():
    t = claude(1)
    t.user("axolotl")
    t.write()
    run()
    assert len(api.search("axolotl").hits) == 1
    sc = state.connect()
    sc.execute("UPDATE sessions SET kind = 'scratch' WHERE session_id = ?",
               (t.session_id,))
    sc.close()
    assert api.search("axolotl").hits == ()
    assert len(api.search("axolotl", scratch=True).hits) == 1


def test_with_no_session_table_nothing_is_left_out(monkeypatch):
    t = claude(1)
    t.user("tapir")
    t.write()
    run()
    os.remove(state.path())
    assert len(api.search("tapir").hits) == 1


def test_the_session_table_is_attached_read_only():
    t = claude(1)
    t.user("tapir")
    t.write()
    run()
    with index.open_read() as r:
        assert r.attach_state(search.STATE)
        with pytest.raises(sqlite3.OperationalError):
            r.conn.execute(f"DELETE FROM {search.STATE}.sessions")
    assert table.row(state.connect(), "claude", t.session_id) is not None


# -- the filters as sets ----------------------------------------------------------------

#: The words of the made index's rows: the rarer, the fewer rows hold them.
WORDS = ("heron", "heron marsh", "marsh reed", "heron reed marsh", "reed", "heron heron")


#: Planner statistics of a large index, so a test sees the plans a large index gets.
BIG = [("rows", "rows_by_session", "1440000 400000 650"), ("rows", "rows_by_time", "1440000 2"),
       ("rows", "rows_by_agent", "10 1"), ("rows", None, "1440000"),
       ("tails", "tails_by_session", "957000 300000 430"), ("tails", "tails_by_time", "957000 2"),
       ("tails", None, "957000")]


def made_index(*, agents=True):
    """An index made row by row, with its session table: two projects and a session the
    table doesn't know, three harnesses, ties, rows without a time, subagents, tool
    results, and sessions of every launch kind. Returns the sessions by name."""
    sessions_made = {
        "a1": ("claude", "alpha", None), "a2": ("claude", "alpha", "fork"),
        "a3": ("codex", "alpha", "scratch"), "b1": ("claude", "beta", None),
        "b2": ("codex", "beta", "child"), "b3": ("opencode", "beta", None),
        "c1": ("codex", "gamma", None),
    }
    rows, tails = [], []
    n = 0
    for name, (harness, label, _kind) in sessions_made.items():
        for k, text in enumerate(WORDS):
            n += 1
            at = None if k == 4 else 1_700_000_000.0 + (n % 5) * 1000.0
            agent = "a0190b0000000009" if agents and k == 5 and name in ("a1", "b3") \
                else None
            rows.append((f"{name}-{k}", harness, name, agent, label, at, "user", text))
            tails.append((f"{name}-t{k}", harness, name, label, at, k % 2, f"{text} out"))
    with index.writer() as writer:
        conn = writer.connect()
        try:
            conn.executemany(
                "INSERT INTO rows (key, harness, session_id, agent_id, label, time, kind, "
                "text, writer, held_in) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'person', 'live')",
                rows)
            conn.executemany(
                "INSERT INTO tails (key, harness, session_id, label, time, failed, text, "
                "held_in) VALUES (?, ?, ?, ?, ?, ?, ?, 'live')", tails)
            index.meta_set(conn, "first_read", "1")
            if not agents:
                conn.execute("DROP INDEX rows_by_agent")
        finally:
            conn.close()
    sc = state.connect()
    try:
        for name, (harness, label, kind) in sessions_made.items():
            if name != "c1":  # a session the table doesn't know
                sc.execute("INSERT INTO sessions (harness, session_id, label, kind, "
                           "settled, newest, written) VALUES (?, ?, ?, ?, 1, 0, 0)",
                           (harness, name, label, kind))
    finally:
        sc.close()
    return sessions_made


def today(monkeypatch, *args, **kw):
    """The answer of today's statement for the same search."""
    with monkeypatch.context() as m:
        m.setattr(search, "sets_usable", lambda conn, *, with_state: False)
        return api.search(*args, **kw)


ALONE = [{}, {"project": "alpha"}, {"project": "gamma"}, {"harness": "codex"},
         {"since": 1_700_002_000.0}, {"subagents": True}, {"scratch": True},
         {"forks": True}]
PAIRS = [{**one, **two} for i, one in enumerate(ALONE[1:]) for two in ALONE[i + 2:]
         if not set(one) & set(two)]


@pytest.mark.parametrize("results", [False, True])
@pytest.mark.parametrize("filters", ALONE + PAIRS, ids=repr)
def test_the_sets_give_todays_hits_in_todays_order(monkeypatch, filters, results):
    made_index()
    for query in ("heron", "heron marsh", "reed heron", "marsh", "nothing heron"):
        for limit in (1, 3, 10, 50):
            new = api.search(query, results=results, limit=limit, **filters)
            old = today(monkeypatch, query, results=results, limit=limit, **filters)
            assert new.hits == old.hits, (query, limit)
            assert (new.widened, new.rows) == (old.widened, old.rows)
    wide = {"scratch": True, "forks": True, "subagents": True, **filters}
    assert api.search("heron", results=results, **wide).hits, "the filters found none"


def test_ties_at_the_edge_of_the_rows_taken_keep_todays_order(monkeypatch):
    made_index()
    taken = []
    read = search._read

    def counted(conn, sets, rows, **kw):
        taken.append(len(rows))
        return read(conn, sets, rows, **kw)

    monkeypatch.setattr(search, "TAKE", 1)
    monkeypatch.setattr(search, "_read", counted)
    for limit in (1, 2, 5):
        new = api.search("reed", limit=limit, forks=True, scratch=True)
        assert new.hits == today(monkeypatch, "reed", limit=limit, forks=True,
                                 scratch=True).hits
    # rows of one score: the newer first, and those without a time last among them
    hits = api.search("reed", limit=50, forks=True, scratch=True).hits
    ties = [(a, b) for a, b in zip(hits, hits[1:]) if a.score == b.score]
    assert ties and any(b.time is None for _, b in ties)
    for a, b in ties:
        assert a.time is not None or b.time is None
        assert a.time is None or b.time is None or a.time >= b.time
    assert 2 in taken and max(taken) > 2  # more were taken past the first two


def test_the_last_look_takes_more_when_it_drops_a_row(monkeypatch):
    made_index()
    admits = search._Sets.admits
    dropped = []

    def drops(self, harness, session_id, *rest):
        if session_id == "a1" and not dropped:
            dropped.append(session_id)
            return False
        return admits(self, harness, session_id, *rest)

    monkeypatch.setattr(search, "TAKE", 2)
    monkeypatch.setattr(search._Sets, "admits", drops)
    hits = api.search("heron", limit=3).hits
    assert dropped and len(hits) == 3


def test_a_relabelled_session_is_found_whole_under_its_new_project():
    made_index()
    before = api.search("heron", project="alpha", limit=50, results=True)
    sc = state.connect()
    sc.execute("UPDATE sessions SET label = 'delta' WHERE session_id = 'a1'")
    sc.close()
    moved = [h for h in before.hits if h.session_id == "a1"]
    after = api.search("heron", project="delta", limit=50, results=True)
    assert moved and [h.key for h in after.hits] == [h.key for h in moved]
    assert {h.project for h in after.hits} == {"delta"}
    assert "a1" not in {h.session_id for h in api.search("heron", project="alpha",
                                                         limit=50).hits}
    unfiltered = [h for h in api.search("heron", limit=50).hits if h.session_id == "a1"]
    assert unfiltered and {h.project for h in unfiltered} == {"delta"}
    # its count and its page go with it: five rows (one is a subagent's) and six tails
    assert api.search("heron", project="delta", results=True).rows == 11
    assert len(api.search("heron", project="delta", results=True,
                          limit=len(moved)).hits) == len(moved)
    assert (api.search("heron", project="alpha", results=True).rows ==
            before.rows - 11)


@pytest.mark.parametrize("how", ["unknown", "no label"])
def test_a_session_the_table_gives_no_label_is_found_by_its_rows_own_label(how):
    made_index()
    sc = state.connect()
    if how == "unknown":
        sc.execute("DELETE FROM sessions WHERE session_id = 'b1'")
    else:
        sc.execute("UPDATE sessions SET label = NULL WHERE session_id = 'b1'")
    sc.close()
    hits = api.search("heron", project="beta", limit=50).hits
    assert "b1" in {h.session_id for h in hits}
    assert {h.project for h in hits} == {"beta"}
    gamma = api.search("heron", project="gamma", harness="codex", limit=50).hits
    assert {h.session_id for h in gamma} == {"c1"}


def test_an_index_without_the_agent_index_runs_todays_statement(monkeypatch):
    made_index(agents=False)
    seen = []
    monkeypatch.setattr(search, "_ranked", lambda *a, **kw: seen.append(a) or [])
    assert len(api.search("heron", limit=50).hits) > 1
    assert seen == []


@pytest.mark.parametrize("steps", [1, 2, 3])
def test_an_index_of_an_older_schema_is_searched(steps):
    from moxi import files, store

    index.index_dir().mkdir(parents=True, exist_ok=True)
    with files.lock(index.lock_path(1), timeout_s=0):
        pass
    conn = store.connect(index.db_path(1), create=True)
    try:
        store.migrate(conn, index.SCHEMA[:steps])
        conn.executemany(
            "INSERT INTO rows (key, harness, session_id, label, time, kind, text) "
            "VALUES (?, 'claude', ?, ?, ?, 'user', ?)",
            [("k1", "s1", "alpha", 1.0, "ibis wing"), ("k2", "s2", "beta", 2.0, "ibis"),
             ("k3", "s3", "alpha", None, "wing ibis ibis")])
        conn.executemany("INSERT INTO tails (key, harness, session_id, label, time, text) "
                         "VALUES (?, 'claude', ?, ?, ?, ?)",
                         [("t1", "s1", "alpha", 1.0, "ibis out")])
        index.meta_set(conn, "first_read", "1")
    finally:
        conn.close()
    files.atomic_write(index.pointer_path(), "index-1.db\n", mode=0o600)
    found = api.search("ibis", project="alpha", results=True, limit=10)
    assert sorted(h.key for h in found.hits) == ["k1", "k3", "t1"]
    assert found.rows == 3
    assert api.search("ibis", counted=False).rows is None


def big_index():
    """An empty index whose planner statistics are a large index's, beside a session
    table with none, as memory keeps it, so the planner plans as it does there."""
    with index.writer() as writer:
        conn = writer.connect()
        try:
            index.meta_set(conn, "first_read", "1")
            conn.execute("ANALYZE")
            conn.execute("DELETE FROM sqlite_stat1")
            conn.executemany("INSERT INTO sqlite_stat1 VALUES (?, ?, ?)", BIG)
        finally:
            conn.close()
    state.connect().close()


def plan_of(conn, sql, params):
    return [row[-1] for row in conn.execute(f"EXPLAIN QUERY PLAN {sql}", params)]


@pytest.mark.parametrize("table", ["rows", "tails"])
@pytest.mark.parametrize("filters", [
    {"project": "alpha"}, {"project": "alpha", "harness": "codex"},
    {"since": 1.0, "harness": "claude"}, {"project": "beta", "since": 1.0}], ids=repr)
def test_the_ranking_reads_no_row_of_the_big_table(table, filters):
    big_index()
    sets = search._Sets(table, subagents=False, kinds_out=("scratch", "fork", "child"),
                        **{"project": None, "since": None, "harness": None, **filters})
    sql, params = sets.ranking()
    with index.open_read(read_only=True) as reader:
        reader.attach_state(search.STATE)
        plan = plan_of(reader.conn, sql, [*params, '"heron"', 10])
    scans = [step for step in plan if re.match(rf"SCAN (r|{table})( |$)", step)]
    assert scans == [], plan
    assert any("_by_session" in step and step.startswith("SEARCH") for step in plan), plan


def test_a_search_not_asked_to_count_gives_the_same_hits_and_no_count(monkeypatch):
    made_index()
    counted = api.search("heron marsh", project="beta", results=True)
    plain = api.search("heron marsh", project="beta", results=True, counted=False)
    assert plain.hits == counted.hits and plain.rows is None and counted.rows > 0
    assert today(monkeypatch, "heron", counted=False).rows is None


@pytest.mark.parametrize("table", ["rows", "tails"])
@pytest.mark.parametrize("filters", [
    {}, {"project": "alpha"}, {"project": "alpha", "harness": "codex"},
    {"since": 1.0}, {"harness": "claude", "since": 1.0}], ids=repr)
def test_the_count_reads_no_row_of_the_big_table(table, filters):
    big_index()
    sets = search._Sets(table, subagents=False, kinds_out=("scratch", "fork", "child"),
                        **{"project": None, "since": None, "harness": None, **filters})
    sql, params = sets.counting()
    with index.open_read(read_only=True) as reader:
        reader.attach_state(search.STATE)
        plan = plan_of(reader.conn, sql, params)
    # with no set to count in, the count goes over the table itself, as `c`
    big = rf"SCAN (r|{table}{'|c' if not filters else ''})( |$)"
    scans = [step for step in plan if re.match(big, step) and "COVERING INDEX" not in step]
    assert scans == [], plan


# -- the time limit and the stop --------------------------------------------------------

class Up:
    """The search's time, run out by the test at a step it names, with no clock."""

    def __init__(self, monkeypatch):
        self.is_up = False
        monkeypatch.setattr(search._Clock, "is_up", lambda clock: self.is_up)

    def after(self, monkeypatch, name, calls=1):
        """Run the time out once `search.<name>` has been called `calls` times."""
        real = getattr(search, name)
        seen = []

        def then(*args, **kw):
            found = real(*args, **kw)
            seen.append(name)
            if len(seen) >= calls:
                self.is_up = True
            return found

        monkeypatch.setattr(search, name, then)


def facts_set(result):
    return (result.tokens, result.old_sessions) == (("heron", "marsh"),
                                                    search.old_session_scope())


def test_a_search_without_a_time_limit_is_never_partial():
    made_index()
    result = api.search("heron marsh", results=True)
    assert result.partial is False and result.rows is not None
    assert result.generation is not None


def test_time_up_before_the_opening_answers_with_the_facts_alone():
    made_index()
    result = api.search("heron marsh", results=True, timeout_s=0)
    assert result.partial is True
    assert (result.hits, result.widened, result.rows, result.generation, result.filling,
            result.unread) == ((), False, None, None, None, ())
    assert facts_set(result) and result.rebuilding is None


def test_time_up_at_the_opening_is_not_an_unreadable_index(monkeypatch):
    made_index()
    up = Up(monkeypatch)

    def locked(*args, **kw):
        up.is_up = True
        raise index.IndexUnreadable("stayed locked")

    monkeypatch.setattr(index, "open_read", locked)
    result = api.search("heron marsh", timeout_s=5)
    assert result.partial and result.generation is None and result.hits == ()


def test_time_up_between_two_passes_keeps_the_finished_ones(monkeypatch):
    made_index()
    whole = api.search("heron marsh", results=True, limit=50)
    first = [h for h in api.search("heron marsh", limit=50).hits if h.every_word]
    up = Up(monkeypatch)
    up.after(monkeypatch, "_best")  # once every word over rows is ranked and read
    result = api.search("heron marsh", results=True, limit=50, timeout_s=60)
    assert result.partial is True
    assert list(result.hits) == first and len(result.hits) < len(whole.hits)
    assert (result.widened, result.rows) == (False, None)
    assert result.generation == whole.generation and facts_set(result)
    assert (result.filling, result.unread) == (whole.filling, whole.unread)


def test_time_up_in_the_any_word_pass_keeps_every_word_hits(monkeypatch):
    made_index()
    whole = api.search("heron marsh", results=True, limit=50)
    assert whole.widened
    up = Up(monkeypatch)
    up.after(monkeypatch, "_best", calls=3)  # every word on both, any word on rows
    result = api.search("heron marsh", results=True, limit=50, timeout_s=60)
    every = [h for h in whole.hits if h.every_word]
    assert result.partial and list(result.hits[:len(every)]) == every
    assert result.widened and result.rows is None
    assert {h.tier for h in result.hits if not h.every_word} == {1}


def test_time_up_in_the_count_keeps_every_hit(monkeypatch):
    made_index()
    whole = api.search("heron marsh", results=True)
    up = Up(monkeypatch)
    real = search._counted

    def counting(*args):
        up.is_up = True
        return real(*args)

    monkeypatch.setattr(search, "_counted", counting)
    result = api.search("heron marsh", results=True, timeout_s=60)
    assert result.partial and result.rows is None
    assert (result.hits, result.widened) == (whole.hits, whole.widened)
    assert result.generation == whole.generation


def test_time_up_before_the_facts_leaves_them_unread(monkeypatch):
    from moxi_memory import roots

    made_index()
    with index.writer() as writer:
        conn = writer.connect()
        index.meta_set(conn, "first_read", "0")
        conn.close()
    assert api.search("heron").filling is not None
    up = Up(monkeypatch)
    real = roots.read_all

    def reading(conn):
        up.is_up = True
        return real(conn)

    monkeypatch.setattr(roots, "read_all", reading)
    result = api.search("heron", timeout_s=60)
    assert result.partial and (result.filling, result.unread, result.hits) == (None, (), ())
    assert result.generation is not None


def test_time_up_inside_a_statement_interrupts_it_and_is_no_unreadable_index(monkeypatch):
    made_index()
    up = Up(monkeypatch)
    monkeypatch.setattr(state, "PROGRESS_STEPS", 1)
    real = search._Clock.on_progress
    calls = []

    def progress(clock):
        calls.append(1)
        up.is_up = len(calls) > 3
        return real(clock)

    monkeypatch.setattr(search._Clock, "on_progress", progress)
    result = api.search("heron marsh", results=True, timeout_s=60)
    assert result.partial and len(calls) > 3 and result.rows is None


def test_time_up_at_the_session_table_is_no_unreadable_state(monkeypatch):
    made_index()
    up = Up(monkeypatch)
    runs_out = [True]

    def broken(self, alias="state"):
        up.is_up = runs_out[0]
        raise sqlite3.DatabaseError("file is not a database")

    monkeypatch.setattr(index.Reader, "attach_state", broken)
    result = api.search("heron", timeout_s=60)
    assert result.partial and result.generation is not None
    runs_out[0] = up.is_up = False
    with pytest.raises(search.StateUnreadable):
        api.search("heron", timeout_s=60)


def test_an_unreadable_index_with_time_left_is_still_unreadable():
    made_index()
    for suffix in ("-wal", "-shm"):
        index.db_path(1).with_name(f"index-1.db{suffix}").unlink(missing_ok=True)
    index.db_path(1).write_bytes(b"this is not a database at all" * 100)
    with pytest.raises(api.IndexUnreadable):
        api.search("heron", timeout_s=60)
    with pytest.raises(api.IndexUnreadable):
        api.search("heron", should_stop=lambda: False)


def test_a_stop_raises_and_gives_no_answer(monkeypatch):
    made_index()
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 2

    with pytest.raises(api.SearchStopped):
        api.search("heron marsh", results=True, should_stop=stop)
    assert not issubclass(api.SearchStopped, api.IndexUnreadable)
    assert len(api.search("heron", should_stop=lambda: False).hits) > 0


def test_a_stop_wins_over_the_time_up(monkeypatch):
    made_index()
    with pytest.raises(api.SearchStopped):
        api.search("heron", timeout_s=0, should_stop=lambda: True)
    up = Up(monkeypatch)
    stopped = []
    up.after(monkeypatch, "_best")
    real = search._best

    def then(*args, **kw):
        found = real(*args, **kw)
        stopped.append(1)
        return found

    monkeypatch.setattr(search, "_best", then)
    with pytest.raises(api.SearchStopped):
        api.search("heron marsh", results=True, timeout_s=60,
                    should_stop=lambda: bool(stopped))


def test_a_stop_inside_a_statement_or_at_an_error_is_a_stop(monkeypatch):
    made_index()
    monkeypatch.setattr(state, "PROGRESS_STEPS", 1)
    progressed = []
    real = search._Clock.on_progress

    def progress(clock):
        progressed.append(1)
        return real(clock)

    monkeypatch.setattr(search._Clock, "on_progress", progress)
    with pytest.raises(api.SearchStopped):
        api.search("heron marsh", should_stop=lambda: len(progressed) > 3)

    def broken(self, alias="state"):
        progressed.extend([1] * 5)
        raise sqlite3.DatabaseError("file is not a database")

    progressed.clear()
    monkeypatch.setattr(index.Reader, "attach_state", broken)
    with pytest.raises(api.SearchStopped):
        api.search("heron", should_stop=lambda: len(progressed) > 3)


def test_a_stop_during_the_opening_is_seen_when_it_ends(monkeypatch):
    made_index()
    real = index.open_read
    opened = []

    def opening(*args, **kw):
        reader = real(*args, **kw)
        opened.append(reader)
        return reader

    monkeypatch.setattr(index, "open_read", opening)
    with pytest.raises(api.SearchStopped):
        api.search("heron", should_stop=lambda: bool(opened))
    assert len(opened) == 1 and opened[0].conn is None  # closed again
