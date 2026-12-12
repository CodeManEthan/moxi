"""Prompt parts: token cuts, units, glue, candidates, counts and choosing."""

import sys

import pytest

from moxi_memory import index, state, weigh

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: memory's index locks with fcntl, so memory doesn't run there")


def make_index(rows):
    """Write `(harness, session, project, time, text)` rows and their session records."""
    with index.writer() as writer:
        conn = writer.connect()
        conn.executemany(
            "INSERT INTO rows (key, harness, session_id, label, time, kind, text) "
            "VALUES (?, ?, ?, ?, ?, 'user', ?)",
            [(f"row-{number}", harness, session_id, project, at, text)
             for number, (harness, session_id, project, at, text) in enumerate(rows)])
        index.meta_set(conn, "first_read", "1")
        conn.commit()
        conn.close()
    sessions = {(harness, session_id, project) for harness, session_id, project, _, _ in rows}
    conn = state.connect()
    conn.executemany(
        "INSERT INTO sessions (harness, session_id, label, newest, written, settled) "
        "VALUES (?, ?, ?, 1, 1, 1)", sessions)
    conn.commit()
    conn.close()


def test_the_cut_uses_searchs_token_test_keeps_separators_and_stops_at_120():
    tokens = weigh.cut("café—fleet-lead\n" + " ".join(f"w{n}" for n in range(200)))
    assert [(token.text, token.before) for token in tokens[:4]] == [
        ("café", ""), ("fleet", "—"), ("lead", "-"), ("w0", "\n")]
    assert len(tokens) == weigh.MAX_TOKENS
    assert search_token_chars("á中_-") == [True, True, True, False, False]


def search_token_chars(text):
    from moxi_memory.search import token_char

    return [token_char(ch) for ch in text]


def test_short_joiners_make_units_and_other_separators_start_clauses():
    found = weigh.units(weigh.cut("fleet-lead moxi_memory.cli ~/tmp, next\tpart\nlast"))
    assert [(unit.tokens, unit.text) for unit in found[:3]] == [
        (("fleet", "lead"), "fleet-lead"),
        (("moxi", "memory", "cli"), "moxi_memory.cli"),
        (("tmp",), "~/tmp"),
    ]
    assert [unit.clause for unit in found] == [True, False, False, True, True, True]


def test_glue_ends_content_runs_and_technical_verbs_are_content():
    glue = weigh.load_glue()
    assert all(word not in glue for word in
               ("open", "point", "read", "run", "start", "supposed", "test"))
    found = weigh.candidates(weigh.units(weigh.cut(
        "pause point and clip producer; launcher was supposed to run test")), glue)
    texts = [candidate.text for candidate in found]
    assert "pause point" in texts and "clip producer" in texts
    assert "launcher was" not in texts and "was supposed" not in texts
    assert "run test" in texts


def test_candidates_are_probed_words_first_then_counted_rarest_first(monkeypatch):
    rows = []
    for number in range(2):
        rows.append(("claude", f"rare-{number}", "one", 10 + number, "rare common"))
    for number in range(2, 10):
        rows.append(("claude", f"common-{number}", "one", 10 + number, "common"))
    make_index(rows)
    probed = []
    counted = []
    real_probe = weigh._probe
    real_count = weigh._session_count

    def probe(conn, candidate):
        probed.append(candidate.text)
        return real_probe(conn, candidate)

    def count(conn, candidate, filters, session_id):
        counted.append(candidate.text)
        return real_count(conn, candidate, filters, session_id)

    monkeypatch.setattr(weigh, "_probe", probe)
    monkeypatch.setattr(weigh, "_session_count", count)
    result = weigh.count("rare common absent", glue=frozenset())
    assert probed[:3] == ["rare", "common", "absent"]
    assert "common absent" not in probed and "rare common absent" not in probed
    assert counted == ["rare common", "rare", "common"]
    assert [(part.candidate.text, len(part.count.sessions)) for part in result.parts] == [
        ("rare common", 2)]
    assert [(item.candidate.text, item.sessions) for item in result.new] == [("absent", 0)]


def candidate(text, *, start, unit_count, tokens, order):
    return weigh.Candidate(start=start, unit_count=unit_count, tokens=tokens,
                           text=text, order=order)


def matched(prefix, count, *, newest=100.0):
    return weigh.Count(sessions=tuple(
        weigh.SessionMatch(harness="claude", session_id=f"{prefix}-{number}",
                           at=newest - number)
        for number in range(count)))


def test_choosing_uses_both_caps_and_scores_phrases_instead_of_words():
    topic = candidate("topic", start=0, unit_count=1, tokens=("topic",), order=0)
    niche = candidate("niche", start=1, unit_count=1, tokens=("niche",), order=1)
    broad = candidate("broad phrase", start=2, unit_count=2,
                      tokens=("broad", "phrase"), order=2)
    specific = candidate("specific phrase", start=4, unit_count=2,
                         tokens=("specific", "phrase"), order=3)
    counts = {
        topic.key: matched("topic", weigh.WORD_COMMON),
        niche.key: matched("niche", weigh.WORD_COMMON - 1),
        broad.key: matched("broad", weigh.PHRASE_COMMON),
        specific.key: matched("specific", 2, newest=300.0),
    }
    parts, new, common, closest = weigh._pick(
        (topic, niche, broad, specific), counts, total_sessions=1000)
    assert [part.candidate.text for part in parts] == ["niche", "specific phrase"]
    assert new == () and common == 2
    assert [item.session.session_id for item in closest] == ["specific-0", "specific-1"]


def test_a_counted_zero_or_one_session_subpart_skips_a_larger_run(monkeypatch):
    make_index([("claude", "one", "p", 1.0, "alpha beta gamma")])
    counted = []
    real_count = weigh._session_count

    def count(conn, candidate, filters, session_id):
        counted.append(candidate.text)
        return real_count(conn, candidate, filters, session_id)

    monkeypatch.setattr(weigh, "_session_count", count)
    weigh.count("alpha beta gamma", glue=frozenset())
    assert "alpha beta" in counted
    assert "alpha beta gamma" not in counted


def test_session_scope_leaves_out_the_named_session_and_default_launch_kinds():
    rows = [
        ("claude", "main-1", "p", 1.0, "zebra"),
        ("claude", "main-2", "p", 2.0, "zebra"),
        ("claude", "scratch", "p", 3.0, "zebra"),
        ("claude", "fork", "p", 4.0, "zebra"),
    ]
    make_index(rows)
    conn = state.connect()
    conn.execute("UPDATE sessions SET kind = 'scratch' WHERE session_id = 'scratch'")
    conn.execute("UPDATE sessions SET kind = 'fork' WHERE session_id = 'fork'")
    conn.commit()
    conn.close()
    default = weigh.count("zebra", glue=frozenset(), session_id="main-1")
    assert [(item.candidate.text, item.sessions) for item in default.new] == [("zebra", 1)]
    included = weigh.count("zebra", glue=frozenset(), session_id="main-1",
                           scratch=True, forks=True)
    assert [(item.candidate.text, len(item.count.sessions)) for item in included.parts] == [
        ("zebra", 3)]


def test_a_project_and_subagent_rows_follow_search_scope():
    make_index([
        ("claude", "one", "alpha", 1.0, "ibis"),
        ("claude", "two", "beta", 2.0, "ibis"),
    ])
    with index.open_read() as reader:
        reader.conn.execute("PRAGMA query_only = 0")
        reader.conn.execute("UPDATE rows SET agent_id = 'agent' WHERE session_id = 'two'")
        reader.conn.commit()
    only_alpha = weigh.count("ibis", glue=frozenset(), project="alpha")
    assert [(item.candidate.text, item.sessions) for item in only_alpha.new] == [("ibis", 1)]
    every = weigh.count("ibis", glue=frozenset(), subagents=True)
    assert [(item.candidate.text, len(item.count.sessions)) for item in every.parts] == [
        ("ibis", 2)]


def test_the_packaged_glue_file_is_utf8_data_inside_the_package():
    glue = weigh.load_glue()
    assert len(glue) == 355
    assert {"the", "was", "yourself"} <= glue


def test_the_test_database_is_read_only_to_the_counter():
    make_index([("claude", "one", "p", 1.0, "heron")])
    before = index.db_path(index.current()).stat().st_mtime_ns
    weigh.count("heron", glue=frozenset())
    after = index.db_path(index.current()).stat().st_mtime_ns
    assert before == after


def test_a_missing_index_raises_searchs_exception():
    with pytest.raises(index.IndexMissing):
        weigh.count("heron", glue=frozenset())


def test_a_broken_index_raises_searchs_exception():
    make_index([("claude", "one", "p", 1.0, "heron")])
    path = index.db_path(index.current())
    for suffix in ("-wal", "-shm"):
        try:
            path.with_name(path.name + suffix).unlink()
        except FileNotFoundError:
            pass
    path.write_bytes(b"not a database" * 100)
    with pytest.raises(index.IndexUnreadable):
        weigh.count("heron", glue=frozenset())


def test_session_rows_can_have_no_time_and_still_count():
    make_index([("claude", "one", "p", None, "tern"),
                ("claude", "two", "p", None, "tern")])
    result = weigh.count("tern", glue=frozenset())
    assert len(result.parts[0].count.sessions) == 2
    assert all(item.at == 0.0 for item in result.parts[0].count.sessions)


def test_two_rows_of_one_session_count_as_one_session():
    rows = [("claude", "one", "p", 1.0, "owl"),
            ("claude", "one", "p", 2.0, "owl")]
    make_index(rows)
    result = weigh.count("owl", glue=frozenset())
    assert [(item.candidate.text, item.sessions) for item in result.new] == [("owl", 1)]


def test_an_unreadable_state_store_raises_searchs_exception():
    make_index([("claude", "one", "p", 1.0, "swift")])
    path = state.path()
    for suffix in ("-wal", "-shm"):
        try:
            path.with_name(path.name + suffix).unlink()
        except FileNotFoundError:
            pass
    path.write_bytes(b"not a database" * 100)
    with pytest.raises(index.StateUnreadable):
        weigh.count("swift", glue=frozenset())
